import os
"""Render one part of one work: speaker voices, Kokoro synthesis, per-printed-word timing."""
import json, os, re, subprocess, collections
import numpy as np
from . import books, speech

SR = 24000
SHORT = 70          # chars: replies shorter than this are rendered with context
CAST = json.load(open(os.path.join(os.path.dirname(__file__), "..", "cast.json")))

import re as _re
_LEX = json.load(open(os.path.join(os.path.dirname(__file__), "..", "lexicon.json")))
_LEX = {k: v for k, v in _LEX.items() if not k.startswith("_")}
_LEX_RE = _re.compile(r"\b(" + "|".join(sorted(map(_re.escape, _LEX), key=len, reverse=True)) + r")\b")

def apply_lexicon(text):
    """Pin the pronunciation of names (misaki inline phonemes). Token text stays the plain word,
    so the letter alignment is unaffected."""
    return _LEX_RE.sub(lambda m: f"[{m.group(1)}](/{_LEX[m.group(1)]}/)", text)

def spec_key(spec):
    return "+".join(f"{k}:{v}" for k, v in sorted(spec.items()))

class Engine:
    def __init__(self):
        import torch
        from kokoro import KPipeline
        self.torch = torch
        self.pipe = KPipeline(lang_code="b", repo_id="hexgrad/Kokoro-82M")
        self._v = {}

    def voice(self, spec):
        k = spec_key(spec)
        if k not in self._v:
            tot = sum(spec.values())
            packs = [self.pipe.load_voice(n) * (w / tot) for n, w in spec.items()]
            self._v[k] = self.torch.stack(packs).sum(0).float() if len(packs) > 1 else packs[0]
        return self._v[k]

    def say(self, text, spec, speed):
        """-> (audio float32, [(token_text, start_s, end_s)])"""
        out, toks, off = [], [], 0.0
        for r in self.pipe(apply_lexicon(text), voice=self.voice(spec), speed=speed, split_pattern=None):
            a = r.audio.numpy().astype(np.float32)
            for t in (r.tokens or []):
                if t.start_ts is not None and t.end_ts is not None and speech.letters(t.text):
                    toks.append((t.text, off + t.start_ts, off + t.end_ts))
            out.append(a); off += len(a) / SR
        return (np.concatenate(out) if out else np.zeros(0, np.float32)), toks

def _tail(text, n=150):
    """Last sentence (or two) of a spoken line, at most n chars, to prime the voice."""
    sents = re.split(r"(?<=[.?!;:])\s+", text.strip())
    out = sents[-1]
    if len(out) < 40 and len(sents) > 1:
        out = sents[-2] + " " + out
    return out[-n:].strip()

def say_ctx(eng, text, spec, speed, ctx):
    """Short replies ('Certainly.') sound flat and identical when synthesised alone: the model picks its
    style from the utterance length and has no context. Speak the previous line's tail first, in the
    same voice, then cut the audio back to where the reply starts."""
    if not ctx:
        return eng.say(text, spec, speed)
    a, kt = eng.say(ctx + " " + text, spec, speed)
    cl = len(speech.letters(ctx)); acc, cut, k0 = 0, None, 0
    for n, (t, st, en) in enumerate(kt):
        if acc >= cl:
            cut, k0 = st, n; break
        acc += len(speech.letters(t))
    if cut is None or acc != cl and acc < cl:
        return eng.say(text, spec, speed)
    cut = max(0.0, cut - 0.06)
    a2 = a[int(cut * SR):]
    return a2, [(t, st - cut, en - cut) for t, st, en in kt[k0:]]

def allowed_speakers(key, parts):
    c = collections.Counter()
    for p in parts:
        for ln in p["lines"]:
            m = speech.LABEL_RE.match(ln["html"])
            if m:
                c[m.group(1).strip().rstrip(":").strip()] += 1
    return {n for n in c if n not in speech.FALSE_LABELS and n.strip(".") == n}

def speaker_map(key):
    fn = os.path.join(os.path.dirname(__file__), "..", "speakers", key + ".json")
    if not os.path.exists(fn):
        return None
    d = json.load(open(fn))
    return {int(k): v for k, v in d["lines"].items()} if d.get("lines") else None   # {"monologue": true} maps have no lines

def line_speaker(key, ln, allowed, reader, smap):
    """-> (speaker, tokens). A speakers/<key>.json file (unlabelled dialogues) overrides label parsing."""
    if smap is not None:
        _, toks = speech.analyse(ln["html"], None)      # a printed label is never read aloud
        return smap.get(ln["i"], reader), toks
    sp, toks = speech.analyse(ln["html"], allowed)
    return sp or reader, toks

def assign_lines(key, lines, allowed, reader, smap):
    """-> [(line, speaker, tokens)]. A line with no label CONTINUES the previous speaker (a speech running over several
    paragraphs, a quoted poem, Lysias' speech read by Phaedrus); only before any label does the default reader speak."""
    out, cur = [], None
    for ln in lines:
        if smap is not None:
            _, toks = speech.analyse(ln["html"], None); who = smap.get(ln["i"], reader)
        else:
            sp, toks = speech.analyse(ln["html"], allowed)
            if sp: cur = sp
            who = cur or reader
        out.append((ln, who, toks))
    return out

def assign_voices(key, speakers_in_order):
    fixed = {**CAST["fixed"], **CAST.get("by_work", {}).get(key, {}).get("fixed", {})}; old = list(CAST["pool"]); young_pool = list(CAST["pool_young"])
    young = set(CAST["young"].get(key, CAST["young"]["_default"]))
    used = {spec_key(v) for n, v in fixed.items() if n in speakers_in_order}
    voices, ki = {}, 0
    def take(pool):
        for spec in pool:
            if spec_key(spec) not in used:
                return spec
        return None
    for n in speakers_in_order:
        if n in fixed:
            voices[n] = fixed[n]; continue
        spec = take(young_pool) if n in young else None
        spec = spec or take(old) or take(young_pool)
        if spec is None:                     # more speakers than voices: reuse the least recently used
            spec = (old + young_pool)[ki % (len(old) + len(young_pool))]; ki += 1
        used.add(spec_key(spec)); voices[n] = spec
    return voices

def _fuzzy_map(P, K):
    """Map each index of letter string P to an index of K using the matching letter runs
    (difflib), interpolating across the gaps. Returns (map, ratio)."""
    import difflib
    sm = difflib.SequenceMatcher(None, P, K, autojunk=False)
    m = [None] * len(P)
    for a, b, n in sm.get_matching_blocks():
        for t in range(n):
            m[a + t] = b + t
    last, nxt = 0, None
    out = list(m)
    i = 0
    while i < len(P):
        if out[i] is None:
            j = i
            while j < len(P) and out[j] is None:
                j += 1
            lo = out[i - 1] + 1 if i > 0 else 0
            hi = out[j] if j < len(P) else len(K) - 1
            span = j - i
            for t in range(i, j):
                out[t] = min(max(lo + int((hi - lo) * (t - i) / max(span, 1)), 0), len(K) - 1)
            i = j
        else:
            i += 1
    hit = [x is not None for x in m]
    return out, sm.ratio(), hit

def align(tokens, idxs, kt, seg_start, seg_dur):
    """Printed-token start times (s, absolute) for the spoken tokens idxs of one chunk.
    Exact when the letter counts agree; otherwise matched by letter sequence (difflib),
    so one odd word does not smear the timing of the whole chunk."""
    lens = [len(speech.letters(tokens[i]["s"])) for i in idxs]
    total = sum(lens)
    ks = [(speech.letters(t), a, b) for t, a, b in kt]
    kl = sum(len(x[0]) for x in ks)
    if total == 0:                           # punctuation only (a lone dash): nothing to time
        return {}, True
    res, ok = {}, kl == total and total > 0
    bounds, acc = [], 0
    for L, a, b in ks:
        bounds.append((acc, acc + len(L), a, b)); acc += len(L)
    if ok:
        pos, j = 0, 0
        for i, L in zip(idxs, lens):
            if L == 0:
                continue
            while j < len(bounds) - 1 and bounds[j][1] <= pos:
                j += 1
            res[i] = seg_start + bounds[j][2]; pos += L
        return res, ok
    if kl > 0 and total > 0:
        P = "".join("".join(speech.letters(tokens[i]["s"])) for i in idxs).lower()
        K = "".join("".join(L) for L, a, b in ks).lower()
        mp, ratio, hit = _fuzzy_map(P, K)
        cover = sum(hit) / max(len(K), 1)       # share of Kokoro's letters found in the printed text
        if ratio >= 0.85 or cover >= 0.9:
            lasthit = max((i for i, h in enumerate(hit) if h), default=-1)
            pos, j, prev = 0, 0, seg_start
            for i, L in zip(idxs, lens):
                if L == 0:
                    continue
                if pos > lasthit:                # trailing words Kokoro gave no timestamp for
                    t = max(seg_start + bounds[-1][3], prev); res[i] = t; prev = t; pos += L
                    continue
                kp = mp[min(pos, len(mp) - 1)]
                while j > 0 and bounds[j][0] > kp:
                    j -= 1
                while j < len(bounds) - 1 and bounds[j][1] <= kp:
                    j += 1
                t = max(seg_start + bounds[j][2], prev)
                res[i] = t; prev = t; pos += L
            return res, True
    if os.environ.get("PP_ALIGN_LOG"):
        with open(os.environ["PP_ALIGN_LOG"], "a") as f:
            f.write(json.dumps({"text": " ".join(tokens[i]["s"] for i in idxs),
                                "kok": [t for t, _, _ in kt]}) + "\n")
    pos = 0                                  # last resort: spread by letter count
    for i, L in zip(idxs, lens):
        res[i] = seg_start + (pos / max(total, 1)) * seg_dur; pos += L
    return res, False

def _sig(text, spec, speed, ctx):
    import hashlib
    return hashlib.sha1(json.dumps([text, spec_key(spec), speed, ctx, _LEX], sort_keys=True).encode()).hexdigest()[:16]

def render_part(eng, key, pi, part, parts_all, lo=0, hi=None, cache_dir="cache/render", assemble=True, log=print):
    """Render lines lo..hi of a part into the per-line cache (resumable), then (assemble=True) join them.
    Each cached line = int16 audio + printed-word start times relative to the line start."""
    if key in CAST.get("greek_works", []):          # Greek text read in Modern Greek pronunciation
        from . import greek
        return greek.render_greek_part(eng, key, pi, part, parts_all, lo, hi, cache_dir, assemble, log)
    if key in CAST.get("latin_works", []):          # Latin text read in Classical pronunciation
        from . import greek
        return greek.render_greek_part(eng, key, pi, part, parts_all, lo, hi, cache_dir, assemble, log, lang="la")
    allowed = allowed_speakers(key, parts_all)
    reader = CAST["readers"].get(key, CAST["reader_default"])
    smap = speaker_map(key)
    every = assign_lines(key, [ln for p in parts_all for ln in p["lines"]], allowed, reader, smap)   # carry-over runs across parts
    mine = {id(ln) for ln in part["lines"]}
    lines = [e for e in every if id(e[0]) in mine]
    seen = []
    for _, n, _ in every:                     # voice assignment stable across all parts of a work
        if n not in seen:
            seen.append(n)
    voices = assign_voices(key, seen)
    cnt = {}
    for _, w, _ in lines: cnt[w] = cnt.get(w, 0) + 1
    log("cast: " + "; ".join(f"{n} x{cnt.get(n,0)} {spec_key(v)}" for n, v in voices.items()))
    if len(allowed) > 1 and len([n for n in cnt if cnt[n]]) == 1:
        log("WARNING: dialogue with several characters is being read in ONE voice")
    wk = CAST.get("by_work", {}).get(key, {})
    speed = wk.get("speed", CAST["speed"])
    GAP = {**CAST["gap_ms"], **wk.get("gap_ms", {})}
    cdir = os.path.join(cache_dir, f"{key}-{pi}"); os.makedirs(cdir, exist_ok=True)
    hi = len(lines) if hi is None else hi
    prev_text, todo = None, 0
    for k, (ln, who, toks) in enumerate(lines):
        this_text = " ".join(x["s"] for x in toks if x["s"])
        chunks = speech.chunk(toks)
        ctx_text = _tail(prev_text) if prev_text is not None and os.environ.get("PP_CTX", "1") != "0" else None
        sig = _sig(this_text, voices[who], speed, ctx_text if len(this_text) < SHORT * max(len(chunks), 1) else None)
        fn = os.path.join(cdir, f"{ln['i']}.npz")
        prev_text_for_next = this_text or prev_text
        if lo <= k < hi:
            have = os.path.exists(fn) and str(np.load(fn)["sig"]) == sig
            if not have:
                t, starts, audio, bad = 0.0, {}, [], 0
                for ci, idxs in enumerate(chunks):
                    text = " ".join(toks[i]["s"] for i in idxs)
                    short = len(text) < SHORT and ctx_text is not None
                    a, kt = say_ctx(eng, text, voices[who], speed, ctx_text if short else None)
                    res, ok = align(toks, idxs, kt, t, len(a) / SR)
                    bad += (not ok)
                    starts.update(res)
                    audio.append(a); t += len(a) / SR
                    if ci < len(chunks) - 1:
                        z = np.zeros(int(SR * GAP["chunk"] / 1000), np.float32); audio.append(z); t += len(z) / SR
                w, nxt = [0.0] * len(toks), None        # silent tokens take the next spoken start
                for i in range(len(toks) - 1, -1, -1):
                    if i in starts:
                        nxt = starts[i]
                    w[i] = nxt if nxt is not None else t
                wav = np.concatenate(audio) if audio else np.zeros(0, np.float32)
                np.savez(fn + ".tmp.npz", a=(np.clip(wav, -1, 1) * 32767).astype(np.int16), w=np.array(w, np.float32),
                         bad=bad, sig=sig)
                os.replace(fn + ".tmp.npz", fn)
                todo += 1
        prev_text = prev_text_for_next
    log(f"cached lines {lo}-{hi} of {len(lines)} ({todo} newly rendered)")
    if not assemble:
        return None, None
    gaps = GAP
    audio, t, prev, entries, bad = [], 0.0, None, [], 0
    for ln, who, toks in lines:
        z = np.load(os.path.join(cdir, f"{ln['i']}.npz"))
        a = z["a"].astype(np.float32) / 32767
        if prev is not None:
            g = np.zeros(int(SR * (gaps["speaker_change"] if who != prev else gaps["paragraph"]) / 1000), np.float32)
            audio.append(g); t += len(g) / SR
        prev = who
        w = [round((t + float(x)) * 1000) for x in z["w"]]
        entries.append({"i": ln["i"], "st": ln["st"], "t": w[0] if w else round(t * 1000), "w": w})
        bad += int(z["bad"])
        audio.append(a); t += len(a) / SR
    wav = np.concatenate(audio) if audio else np.zeros(0, np.float32)
    return wav, {"v": 2, "key": key, "part": pi, "title": part["title"], "dur": round(len(wav) / SR * 1000),
                 "voices": {n: spec_key(v) for n, v in voices.items()}, "misaligned_chunks": bad, "entries": entries}

def pitch_shift(wav, semitones):
    """Shift pitch without changing speed (age through pitch/timbre, never tempo)."""
    if not semitones:
        return wav
    import soundfile as sf
    sf.write("/tmp/_ps_in.wav", wav, SR)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "/tmp/_ps_in.wav", "-af",
                    f"rubberband=pitch={2 ** (semitones / 12):.5f}:formant=shifted", "/tmp/_ps_out.wav"], check=True)
    out, _ = sf.read("/tmp/_ps_out.wav", dtype="float32")
    return out

def encode_m4a(wav, path, kbps=48):
    import soundfile as sf, tempfile
    tmp = path + ".wav"
    sf.write(tmp, wav, SR)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-af", "loudnorm=I=-19:TP=-2:LRA=9",
                    "-ac", "1", "-ar", "24000", "-c:a", "aac", "-b:a", f"{kbps}k", "-movflags", "+faststart", path], check=True)
    os.remove(tmp)
