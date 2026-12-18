"""Render one part of one work: speaker voices, Kokoro synthesis, per-printed-word timing."""
import json, os, re, subprocess, collections
import numpy as np
from . import books, speech

SR = 24000
CAST = json.load(open(os.path.join(os.path.dirname(__file__), "..", "cast.json")))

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
        for r in self.pipe(text, voice=self.voice(spec), speed=speed, split_pattern=None):
            a = r.audio.numpy().astype(np.float32)
            for t in (r.tokens or []):
                if t.start_ts is not None and t.end_ts is not None and speech.letters(t.text):
                    toks.append((t.text, off + t.start_ts, off + t.end_ts))
            out.append(a); off += len(a) / SR
        return (np.concatenate(out) if out else np.zeros(0, np.float32)), toks

def allowed_speakers(key, parts):
    c = collections.Counter()
    for p in parts:
        for ln in p["lines"]:
            m = speech.LABEL_RE.match(ln["html"])
            if m:
                c[m.group(1).strip().rstrip(":").strip()] += 1
    return {n for n in c if n not in speech.FALSE_LABELS and n.strip(".") == n}

def assign_voices(key, speakers_in_order):
    fixed = CAST["fixed"]; pool = list(CAST["pool"]); used = {spec_key(v) for n, v in fixed.items() if n in speakers_in_order}
    voices, k = {}, 0
    for n in speakers_in_order:
        if n in fixed:
            voices[n] = fixed[n]; continue
        for _ in range(len(pool) + 1):
            spec = pool[k % len(pool)]; k += 1
            if spec_key(spec) not in used:
                break
        used.add(spec_key(spec)); voices[n] = spec
    return voices

def align(tokens, idxs, kt, seg_start, seg_dur):
    """Printed-token start times (s, absolute) for the spoken tokens idxs of one chunk."""
    lens = [len(speech.letters(tokens[i]["s"])) for i in idxs]
    total = sum(lens)
    ks = [(speech.letters(t), a, b) for t, a, b in kt]
    kl = sum(len(x[0]) for x in ks)
    res, ok = {}, kl == total and total > 0
    if ok:
        bounds, acc = [], 0
        for L, a, b in ks:
            bounds.append((acc, acc + len(L), a, b)); acc += len(L)
        pos, j = 0, 0
        for i, L in zip(idxs, lens):
            if L == 0:
                continue
            while j < len(bounds) - 1 and bounds[j][1] <= pos:
                j += 1
            res[i] = seg_start + bounds[j][2]; pos += L
    else:                                    # fallback: spread by letter count
        pos = 0
        for i, L in zip(idxs, lens):
            res[i] = seg_start + (pos / max(total, 1)) * seg_dur; pos += L
    return res, ok

def render_part(eng, key, pi, part, parts_all, log=print):
    allowed = allowed_speakers(key, parts_all)
    reader = CAST["readers"].get(key, CAST["reader_default"])
    lines = []
    for ln in part["lines"]:
        sp, toks = speech.analyse(ln["html"], allowed)
        lines.append((ln, sp or reader, toks))
    order = []
    for ln in parts_all:
        pass
    seen = []
    for p in parts_all:                       # voice assignment stable across all parts of a work
        for ln in p["lines"]:
            sp, _ = speech.analyse(ln["html"], allowed)
            n = sp or reader
            if n not in seen:
                seen.append(n)
    voices = assign_voices(key, seen)
    gaps = CAST["gap_ms"]; speed = CAST["speed"]
    audio, t, prev = [], 0.0, None
    entries, bad = [], 0
    def put(a):
        nonlocal t
        audio.append(a); t += len(a) / SR
    def silence(ms):
        put(np.zeros(int(SR * ms / 1000), np.float32))
    for ln, who, toks in lines:
        if prev is not None:
            silence(gaps["speaker_change"] if who != prev else gaps["paragraph"])
        prev = who
        starts = {}
        line_t0 = t
        for ci, idxs in enumerate(speech.chunk(toks)):
            text = " ".join(toks[i]["s"] for i in idxs)
            a, kt = eng.say(text, voices[who], speed)
            res, ok = align(toks, idxs, kt, t, len(a) / SR)
            bad += (not ok)
            for i, s in res.items():
                starts[i] = s
            put(a)
            if ci < len(speech.chunk(toks)) - 1:
                silence(gaps["chunk"])
        w, nxt = [None] * len(toks), None        # silent tokens take the next spoken start
        for i in range(len(toks) - 1, -1, -1):
            if i in starts:
                nxt = starts[i]
            w[i] = nxt if nxt is not None else t
        entries.append({"i": ln["i"], "st": ln["st"], "t": round((w[0] if w else line_t0) * 1000), "w": [round(x * 1000) for x in w]})
    wav = np.concatenate(audio) if audio else np.zeros(0, np.float32)
    return wav, {"v": 2, "key": key, "part": pi, "title": part["title"], "dur": round(len(wav) / SR * 1000),
                 "voices": {n: spec_key(v) for n, v in voices.items()}, "misaligned_chunks": bad, "entries": entries}

def encode_m4a(wav, path, kbps=48):
    import soundfile as sf, tempfile
    tmp = path + ".wav"
    sf.write(tmp, wav, SR)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-af", "loudnorm=I=-19:TP=-2:LRA=9",
                    "-ac", "1", "-ar", "24000", "-c:a", "aac", "-b:a", f"{kbps}k", "-movflags", "+faststart", path], check=True)
    os.remove(tmp)
