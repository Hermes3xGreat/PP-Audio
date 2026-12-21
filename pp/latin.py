"""Latin -> phonemes in Classical (restored) pronunciation, within Kokoro's phoneme set.
Vowel length is not marked in the printed texts, so vowels are pure and length comes from the model's own rhythm;
stress follows the classical rule (heavy penult, else antepenult). Elision is applied inside a verse line."""
import re, unicodedata
V = "aeiouy"
NOENCL = {"atque","neque","quoque","itaque","denique","usque","namque","quisque","uterque","ubique","undique","utique",
          "plerique","quicumque","ubicumque","utcumque","quandoque","aliquando","absque","nonne","ergone","anne","utrumne",
          "sine","bene","male","pone","tene","mene","iterum","quisquam","atqui","nisi","quasi","sive","neve","seu","ceu","itane","nempe","tamen"}
ENCL = ("que", "ne", "ve")
LIQ = "lr"
MUTA = "pbtdcgkf"

def norm(w):
    w = unicodedata.normalize("NFD", w.lower())
    w = "".join(c for c in w if not unicodedata.combining(c))
    w = w.replace("æ", "ae").replace("œ", "oe").replace("j", "i").replace("k", "c")
    return re.sub(r"[^a-z]", "", w)

def letters_to_segs(w):
    """-> list of (kind, text): kind 'V' vowel nucleus / diphthong, 'C' consonant phonemes"""
    out, i, n = [], 0, len(w)
    def isv(j): return j < n and w[j] in V
    while i < n:
        c = w[i]
        nxt = w[i + 1] if i + 1 < n else ""
        if c in "ae" and nxt in ("e", "i") and False: pass
        if w[i:i + 2] == "ae": out.append(("V", "I", True)); i += 2; continue
        if w[i:i + 2] == "oe": out.append(("V", "Y", True)); i += 2; continue
        if w[i:i + 2] == "au" and isv(i + 2) is False: out.append(("V", "W", True)); i += 2; continue
        if c == "q": out.append(("C", "k")); i += 1
        elif c == "u" and (i > 0 and w[i - 1] == "q" and isv(i + 1)):
            out.append(("C", "w")); i += 1
        elif c == "u" and i > 1 and w[i - 1] == "g" and w[i - 2] == "n" and isv(i + 1):
            out.append(("C", "w")); i += 1
        elif c == "u" and i > 0 and w[i - 1] == "s" and w[i:i + 3] == "uav":
            out.append(("C", "w")); i += 1
        elif c == "u" and (i == 0 or w[i - 1] in V) and isv(i + 1) and not (i == 0 and False):
            out.append(("C", "w")); i += 1
        elif c == "v": out.append(("C", "w")); i += 1
        elif c == "i" and isv(i + 1) and (i == 0 or w[i - 1] in V):
            out.append(("C", "j")); i += 1
        elif c in V: out.append(("V", {"a": "a", "e": "e", "i": "i", "o": "o", "u": "u", "y": "i"}[c], False)); i += 1
        elif c == "c": out.append(("C", "k")); i += 1 if nxt != "h" else 2
        elif c == "g": out.append(("C", "ŋ" if nxt == "n" else "ɡ")); i += 1
        elif c == "p": out.append(("C", "p")); i += 1 if nxt != "h" else 2
        elif c == "t": out.append(("C", "t")); i += 1 if nxt != "h" else 2
        elif c == "r": out.append(("C", "ɾ")); i += 1 if nxt != "h" else 2
        elif c == "h": i += 1
        elif c == "x": out.append(("C", "ks")); i += 1
        elif c == "z": out.append(("C", "z")); i += 1
        elif c == "s": out.append(("C", "s")); i += 1
        else: out.append(("C", {"b": "b", "d": "d", "f": "f", "l": "l", "m": "m", "n": "n"}.get(c, ""))); i += 1
    return out

def accent_index(segs, encl):
    nuc = [k for k, s in enumerate(segs) if s[0] == "V"]
    if encl: nuc = nuc[:len(nuc)]        # stress computed on the base word, below
    if len(nuc) <= 1: return None
    return nuc

def word(w):
    raw = w
    w = norm(w)
    if not w: return ""
    base, encl = w, False
    if w not in NOENCL:
        for e in ENCL:
            if w.endswith(e) and len(w) > len(e) + 1:
                base, encl = w[:-len(e)], True; break
    segs = letters_to_segs(w)
    nb = len(letters_to_segs(base)) if encl else len(segs)
    nuc = [k for k, s in enumerate(segs[:nb]) if s[0] == "V"]
    stress_k = None
    if encl:
        stress_k = nuc[-1] if nuc else None             # base's last syllable (the syllable before the enclitic)
        # classical rule: syllable before enclitic -que is stressed
    elif len(nuc) >= 2:
        pen = nuc[-2]
        after = segs[pen + 1:nuc[-1]]
        cons = [s[1] for s in after]
        heavy = segs[pen][2] or len(after) >= 3 or (len(after) == 2 and not (after[0][1] in MUTA + "ɡ" and after[1][1] in "lɾ"))
        if len(after) == 2 and after[0][1] == "ks": heavy = True
        if len(after) == 1 and after[0][1] in ("ks", "z"): heavy = True
        stress_k = pen if heavy or len(nuc) == 2 else nuc[-3]
    out = []
    for k, s in enumerate(segs):
        out.append(("ˈ" if k == stress_k else "") + s[1])
    return "".join(out)

def token_phonemes(tok):
    if not re.search(r"[A-Za-zÀ-ÿ]", tok): return ""
    ph = word(tok)
    tail = tok.rstrip()[-1:]
    return ph + {",": ",", ";": ",", ".": ".", ":": ",", "?": "?", "!": "!", "—": ","}.get(tail, "")

def verse_phonemes(tokens):
    """per printed token phonemes with elision inside the line"""
    nm = [norm(t) for t in tokens]
    res = [token_phonemes(t) for t in tokens]
    for i in range(len(tokens) - 1):
        if not nm[i] or not res[i]: continue
        j = i + 1
        while j < len(tokens) and not nm[j]: j += 1
        if j >= len(tokens): break
        w, n = nm[i], nm[j]
        starts_v = n[0] in V or (n[0] == "h" and len(n) > 1 and n[1] in V)
        if not starts_v or not tokens[i].rstrip()[-1:].isalpha(): continue
        if len(w) > 1 and w[-1] in V:
            res[i] = _drop_final(res[i], 1)
        elif len(w) > 2 and w[-2] in V and w[-1] == "m":
            res[i] = _drop_final(res[i], 2)
    return res

def _drop_final(ph, k):
    # remove the last vowel (and following m) from the phoneme string
    trail = re.match(r".*?([,.?!]*)$", ph).group(1)
    core = ph[:len(ph) - len(trail)]
    if k == 2: core = core[:-1] if core.endswith("m") else core
    core = re.sub(r"ˈ?(?:[aeiouIWY])$", "", core)
    return core + trail
