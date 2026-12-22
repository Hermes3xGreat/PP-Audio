"""Greek texts read in Modern (standard) Greek pronunciation.

Kokoro has no Greek voice, so the Greek is turned into phonemes here (polytonic -> Modern Greek IPA, restricted to
Kokoro's phoneme set) and the phoneme string goes straight to the model with an ordinary voice. Word timings come from
the model's per-phoneme durations, so the read-along follows the printed Greek words exactly."""
import re, unicodedata, os, json
import numpy as np

SR = 24000
VOW = "αεηιουω"
FRONT = "ei"
VOICELESS = "κξπστφχψθ"
STRESS_MARKS = {"\u0301", "\u0300", "\u0342"}     # acute, grave, circumflex
DIA = "\u0308"
PUNCT = {",": ",", ".": ".", "·": ";", "·": ";", ";": "?", "?": "?", "—": ",", ":": ":", "!": "!"}

_VOCAB = None
def vocab():
    global _VOCAB
    if _VOCAB is None:
        import huggingface_hub
        p = huggingface_hub.hf_hub_download("hexgrad/Kokoro-82M", "config.json")
        _VOCAB = set(json.load(open(p))["vocab"].keys())
    return _VOCAB

def _units(word):
    """-> [(base letter, accented, diaeresis)] ; breathings, iota subscript and elision marks dropped."""
    out = []
    for ch in unicodedata.normalize("NFD", word.lower().replace("ς", "σ")):
        if unicodedata.combining(ch):
            if out and ch in STRESS_MARKS:
                out[-1][1] = True
            elif out and ch == DIA:
                out[-1][2] = True
            continue
        if "α" <= ch <= "ω":
            out.append([ch, False, False])
    return out

def word(w):
    u = _units(w)
    segs, i = [], 0                      # seg: dict(v, ph, st, c)
    while i < len(u):
        c, acc, dia = u[i]
        nxt = u[i + 1] if i + 1 < len(u) else None
        if c in VOW:
            if nxt and nxt[0] in "ιυ" and not nxt[2] and c in "αεοηυω":
                pair = c + nxt[0]
                st = acc or nxt[1]
                ph = None
                if pair in ("αι",): ph = "e"
                elif pair in ("ει", "οι", "υι"): ph = "i"
                elif pair == "ου": ph = "u"
                elif pair in ("αυ", "ευ", "ηυ"):
                    after = u[i + 2][0] if i + 2 < len(u) else None
                    f = after is None or after in VOICELESS
                    ph = {"α": "a", "ε": "e", "η": "i"}[c] + ("f" if f else "v")
                if ph:
                    segs.append(dict(v=True, ph=ph, st=st)); i += 2; continue
            ph = {"α": "a", "ε": "e", "η": "i", "ι": "i", "ο": "o", "υ": "i", "ω": "o"}[c]
            segs.append(dict(v=True, ph=ph, st=acc)); i += 1; continue
        segs.append(dict(v=False, c=c, st=False)); i += 1
    out, k = [], 0
    def front(j):
        return j < len(segs) and segs[j]["v"] and segs[j]["ph"][0] in FRONT
    while k < len(segs):
        s = segs[k]
        if s["v"]:
            out.append(("ˈ" if s["st"] else "") + s["ph"]); k += 1; continue
        c = s["c"]
        n = segs[k + 1]["c"] if k + 1 < len(segs) and not segs[k + 1]["v"] else None
        if c == "μ" and n == "π":
            out.append("b" if k == 0 else "mb"); k += 2; continue
        if c == "ν" and n == "τ":
            out.append("d" if k == 0 else "nd"); k += 2; continue
        if c == "τ" and n == "σ":
            out.append("ʦ"); k += 2; continue
        if c == "τ" and n == "ζ":
            out.append("ʣ"); k += 2; continue
        if c == "γ" and n in ("γ", "κ"):
            out.append("ɡ" if k == 0 else "ŋɡ"); k += 2; continue
        if c == "γ" and n == "ξ":
            out.append("ŋks"); k += 2; continue
        if c == "γ" and n == "χ":
            out.append("ŋx"); k += 2; continue
        if n == c and c in "λνμστκπρ":      # doubled consonant is read single
            k += 1; continue
        m = {"β": "v", "δ": "ð", "ζ": "z", "θ": "θ", "λ": "l", "μ": "m", "ν": "n", "ξ": "ks", "π": "p",
             "ρ": "ɾ", "τ": "t", "φ": "f", "ψ": "ps"}
        if c == "γ": out.append("ʝ" if front(k + 1) else "ɣ")
        elif c == "κ": out.append("c" if front(k + 1) else "k")
        elif c == "χ": out.append("ç" if front(k + 1) else "x")
        elif c == "σ": out.append("z" if n in ("β", "γ", "δ", "μ") else "s")
        else: out.append(m.get(c, ""))
        k += 1
    ph = "".join(out)
    # only the first stress mark in a word survives
    first = ph.find("ˈ")
    if first >= 0:
        ph = ph[:first + 1] + ph[first + 1:].replace("ˈ", "")
    return ph

def token_phonemes(tok):
    """One printed whitespace token -> phonemes (with its trailing punctuation); '' for a silent token."""
    letters = "".join(ch for ch in tok if "\u0370" <= ch <= "\u03ff" or "\u1f00" <= ch <= "\u1fff")
    if not letters:
        return ""
    ph = word(tok)
    tail = tok.rstrip()[-1:]
    if tail in PUNCT:
        ph += PUNCT[tail]
    return ph

def clean(ph):
    v = vocab()
    return "".join(ch for ch in ph if ch in v)

# ------------------------------------------------------------------------------------------------ rendering

def printed_words(html):
    """The player's own tokenisation: whitespace tokens of the entry text, <br> as a space, [bracketed] spans skipped."""
    t = re.sub(r"<br\s*/?>", " ", html)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"\[[^\]]*\]", lambda m: " " * len(m.group(0)), t)
    return [m.group(0) for m in re.finditer(r"\S+", t)], re.sub(r"\[[^\]]*\]", " ", re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", html)))

def verses(html):
    """Verse lines of an entry as lists of printed tokens (bracketed verses are silent)."""
    t = re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", html))
    t = re.sub(r"\[[^\]]*\]", lambda m: re.sub(r"\S", " ", m.group(0)), t)
    return [ln.split() for ln in t.split("\n")]

def say_phonemes(eng, ph, spec, speed):
    """-> audio float32, per-character (start, end) in seconds of the cleaned phoneme string."""
    from kokoro import KPipeline
    pack = eng.voice(spec)
    out = KPipeline.infer(eng.pipe.model, ph, pack, speed)
    dur = out.pred_dur.detach().cpu().numpy().astype(np.float64)
    audio = out.audio.detach().cpu().numpy().astype(np.float32)
    t0 = max(0.0, dur[0] - 3) / 40.0
    ends = t0 + np.cumsum(dur[1:1 + len(ph)]) / 40.0
    starts = np.concatenate([[t0], ends[:-1]])
    # the model's frame total and the audio length agree within a frame; scale to be exact
    total = len(audio) / SR
    if ends[-1] > 0:
        k = min(1.0, total / (t0 + dur[1:].sum() / 40.0)) if (t0 + dur[1:].sum() / 40.0) else 1.0
        starts, ends = starts * k, ends * k
    return audio, starts, ends

def _greek_verse(v):
    return [clean(token_phonemes(t)) for t in v]

def _split_long(v, phf, limit):
    """split a token list into pieces whose phoneme string stays under limit, preferring punctuation breaks"""
    phs = phf(v); pieces, cur, ln = [], [], 0
    for tok, ph in zip(v, phs):
        cur.append((tok, ph)); ln += len(ph) + 1
        if ln > limit * 0.6 and tok.rstrip()[-1:] in ",;:.?!—" or ln > limit:
            pieces.append(cur); cur, ln = [], 0
    if cur: pieces.append(cur)
    return pieces

def render_entry(eng, tokens_by_verse, spec, speed, gap_chunk, verse_fn=None, limit=330, max_pieces=2):
    """tokens_by_verse -> (audio, [start_s per printed token])"""
    verse_fn = verse_fn or _greek_verse
    flat = [t for v in tokens_by_verse for t in v]
    starts = [None] * len(flat)
    base, units = 0, []
    for v in tokens_by_verse:
        if not v: continue
        phs = verse_fn(v)
        if len(" ".join(phs)) > limit:
            for pc in _split_long(v, lambda _: phs, limit):
                units.append([(base + k, ph) for k, (_, ph) in enumerate(pc)]); 
                base += len(pc)
            continue
        units.append([(base + k, ph) for k, ph in enumerate(phs)]); base += len(v)
    groups, cur, ln = [], [], 0
    for u in units:
        l = len(" ".join(ph for _, ph in u if ph))
        if cur and (len(cur) >= max_pieces or ln + l > limit):
            groups.append(cur); cur, ln = [], 0
        cur.append(u); ln += l + 1
    if cur: groups.append(cur)
    audio, t = [], 0.0
    for gi, g in enumerate(groups):
        s, pos, idx = "", [], []
        for u in g:
            for wi, ph in u:
                idx.append(wi)
                if not ph: pos.append(None); continue
                if s: s += " "
                pos.append((len(s), len(s) + len(ph))); s += ph
        s = s.rstrip(" ")
        if not s: continue
        a, st, en = say_phonemes(eng, s, spec, speed)
        for wi, p in zip(idx, pos):
            if p is not None: starts[wi] = t + float(st[p[0]])
        audio.append(a); t += len(a) / SR
        if gi < len(groups) - 1:
            z = np.zeros(int(SR * gap_chunk / 1000), np.float32); audio.append(z); t += len(z) / SR
    nxt = t
    for i in range(len(starts) - 1, -1, -1):
        if starts[i] is None: starts[i] = nxt
        else: nxt = starts[i]
    return (np.concatenate(audio) if audio else np.zeros(0, np.float32)), starts

def render_greek_part(eng, key, pi, part, parts_all, lo=0, hi=None, cache_dir="cache/render", assemble=True, log=print, lang="el"):
    from . import render as R
    wk = R.CAST.get("by_work", {}).get(key, {})
    speed = wk.get("speed", R.CAST["speed"])
    GAP = {**R.CAST["gap_ms"], **wk.get("gap_ms", {})}
    reader = R.CAST["readers"].get(key, R.CAST["reader_default"])
    spec = R.assign_voices(key, [reader])[reader]
    log(f"cast: {reader} {R.spec_key(spec)} ({lang}, speed {speed})")
    lines = part["lines"]
    hi = len(lines) if hi is None else hi
    cdir = os.path.join(cache_dir, f"{key}-{pi}"); os.makedirs(cdir, exist_ok=True)
    import hashlib
    todo = 0
    for k, ln in enumerate(lines):
        if not (lo <= k < hi):
            continue
        vs = verses(ln["html"])
        sig = hashlib.sha1(json.dumps([vs, R.spec_key(spec), speed, GAP["chunk"], "g2" if lang == "el" else "l1"], ensure_ascii=False).encode()).hexdigest()[:16]
        fn = os.path.join(cdir, f"{ln['i']}.npz")
        if os.path.exists(fn) and str(np.load(fn)["sig"]) == sig:
            continue
        if lang == "la":
            from . import latin
            a, st = render_entry(eng, vs, spec, speed, GAP["chunk"], lambda v: [clean(x) for x in latin.verse_phonemes(v)], 330, wk.get("verse_pieces", 2) if len(vs) > 1 else 1)
        else:
            a, st = render_entry(eng, vs, spec, speed, GAP["chunk"])
        np.savez(fn + ".tmp.npz", a=(np.clip(a, -1, 1) * 32767).astype(np.int16), w=np.array(st, np.float32), bad=0, sig=sig)
        os.replace(fn + ".tmp.npz", fn); todo += 1
    log(f"cached lines {lo}-{hi} of {len(lines)} ({todo} newly rendered)")
    if not assemble:
        return None, None
    audio, t, prev, entries = [], 0.0, False, []
    for ln in lines:
        z = np.load(os.path.join(cdir, f"{ln['i']}.npz"))
        a = z["a"].astype(np.float32) / 32767
        if prev:
            g = np.zeros(int(SR * GAP["paragraph"] / 1000), np.float32); audio.append(g); t += len(g) / SR
        prev = True
        w = [round((t + float(x)) * 1000) for x in z["w"]]
        entries.append({"i": ln["i"], "st": ln["st"], "t": w[0] if w else round(t * 1000), "w": w})
        audio.append(a); t += len(a) / SR
    wav = np.concatenate(audio) if audio else np.zeros(0, np.float32)
    return wav, {"v": 2, "key": key, "part": pi, "title": part["title"], "dur": round(len(wav) / SR * 1000),
                 "voices": {reader: R.spec_key(spec)}, "misaligned_chunks": 0, "entries": entries}
