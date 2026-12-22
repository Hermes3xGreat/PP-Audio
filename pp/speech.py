"""Printed text -> spoken text, keeping a per-printed-word map (read-along needs it).

A printed token is any whitespace-separated word of the page text (speaker labels included,
exactly as the reader tokenises). Each gets a spoken form, or '' when it is not read aloud
(speaker labels, editor's notes, brackets, figure labels). Silent tokens take the timing of the
next spoken one."""
import re
from num2words import num2words

LABEL_RE = re.compile(r'^<span class="speaker-label">([^<]*)</span>')
FALSE_LABELS = {"Again", "Thus", "Truthfulness", "Impossible", "True.", "Good.", "Yes", "No", "Certainly"}
NOTE_RE = re.compile(
    r"^(?:compare|cp\.?|cf\.?|greek\b|i\.e\.|il\.?|od\.?|iliad\b|odyssey\b|Or\b|The reading|In allusion|"
    r"A fragment|See\b|Sc\.|Lit\.|Literally|Works and Days|Probably\b|Perhaps\b|Read\b|\d+$)", re.I)
CAP_OR = re.compile(r"^Or\b")           # capital "Or," opens an editor's alternative; lowercase "or" is Plato's
ABBR = {"etc.": "et cetera", "viz.": "namely", "i.e.": "that is", "e.g.": "for example", "cp.": "compare",
        "Dr.": "Doctor", "mss.": "manuscripts", "St.": "Saint", "Mr.": "Mister"}

def split_label(html, allowed):
    m = LABEL_RE.match(html)
    if not m:
        return None
    name = m.group(1).strip().rstrip(":").strip()
    return name if (allowed is None or name in allowed) else None

def plain(html):
    t = re.sub(r"<br\s*/?>", " ", html)
    t = re.sub(r'<span class="hv-steph">[^<]*</span>', "", t)
    return re.sub(r"<[^>]+>", "", t).replace("\u00a0", " ")

def _silent_mask(text, label_len):
    mask = [False] * len(text)
    for k in range(label_len):
        mask[k] = True
    for m in re.finditer(r"\([^()]*\)", text):
        inner = m.group(0)[1:-1].strip()
        if NOTE_RE.match(inner) and (not inner.lower().startswith("or") or CAP_OR.match(inner)):
            for k in range(m.start(), m.end()):
                mask[k] = True
    for m in re.finditer(r"(?<!\S)\d+\.[a-z]\.(?!\S)", text):          # hypothesis labels "1.a." (Parmenides)
        for k in range(m.start(), m.end()):
            mask[k] = True
    for m in re.finditer(r"\[[^\]]*\]", text):
        for k in range(m.start(), m.end()):
            mask[k] = True
    return mask

POETIC = {"o’er": "over", "ne’er": "never", "e’er": "ever", "e’en": "even", "th’": "the", "ev’n": "even", "hast’ning": "hastening",
          "o'er": "over", "ne'er": "never", "e'er": "ever", "e'en": "even", "th'": "the"}
_APOS = "’'"
def _poetic(part):
    """Dryden-style elisions are spelled out so the voice says the full word: provok’d -> provoked, heav’n -> heaven."""
    core = part.rstrip(",;:.!?)”\"")
    tail = part[len(core):]
    low = core.lower()
    if low in POETIC:
        w = POETIC[low]; return (w.capitalize() if core[:1].isupper() else w) + tail
    core = re.sub(r"([A-Za-z])[’'](d|ds)(?![A-Za-z])", lambda m: m.group(1) + ("" if m.group(1).lower() == "e" else "e") + m.group(2), core)
    core = re.sub(r"([A-Za-z])[’'](?=(?:n|ns|r|rs|ry|ring|rous|ral|ning|ling|rd|ver|vn)(?![A-Za-z]))", lambda m: m.group(1) + "e", core)
    core = re.sub(r"([A-Za-z])[’'](?=(?:ll|st|th)?(?![A-Za-z]))", lambda m: m.group(0), core)
    return core + tail

def _speak(part):
    if "’" in part or "'" in part:
        part = _poetic(part)
    part = part.replace("Ο", "O").replace("*", "").replace("†", "").replace("‡", "")
    low = part.lower()
    for k, v in ABBR.items():
        if low == k or low.rstrip(",;:)") == k:
            return v + part[len(k):]
    def num(m):
        s = m.group(0).replace(",", "")
        try:
            return " " + num2words(int(s)).replace("-", " ").replace(",", "") + " "
        except Exception:
            return m.group(0)
    part = re.sub(r"\d[\d,]*\d|\d", num, part)
    return re.sub(r"\s+", " ", part).strip()

def analyse(html, allowed):
    """-> (speaker or None, tokens[{p: printed, s: spoken}])"""
    speaker = split_label(html, allowed)
    text = plain(html)
    label_len = 0
    if speaker is None and allowed is None:      # plain-text labels ("Socrates. ...") in a mapped work are silent too
        pm = re.match(r"\s*(Socrates|Clitophon)\.\s", text)
        if pm: label_len = len(pm.group(0)) - 1
    if speaker is not None:
        lm = re.match(r"\s*" + re.escape(speaker) + r"\s*:", text)
        label_len = len(lm.group(0)) if lm else 0
    sm = re.match(r'\s*<span class="sec-num">([^<]*)</span>', html)
    if sm:                                          # section numeral of a heading ("II.") is silent
        label_len = max(label_len, len(sm.group(1)) + (len(text) - len(text.lstrip())))
    mask = _silent_mask(text, label_len)
    if re.match(r"\s*<em>", html) and re.search(r"</em>\s*$", html) and len(text) > 200 and html.count("<em>") == 1:
        mask = [True] * len(text)                  # an editor's italic introduction to the work is not read
    toks = []
    for m in re.finditer(r"\S+", text):
        kept = "".join(c for c, s in zip(text[m.start():m.end()], mask[m.start():m.end()]) if not s)
        spoken = _speak(kept) if kept.strip() else ""
        toks.append({"p": m.group(0), "s": spoken})
    return speaker, toks

def letters(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())

def chunk(tokens, limit=380):
    """Group consecutive spoken tokens into sentence-ish chunks. -> list of lists of token indices."""
    chunks, cur, size = [], [], 0
    for k, t in enumerate(tokens):
        if not t["s"]:
            continue
        cur.append(k); size += len(t["s"]) + 1
        end = re.search(r"[.?!;:][\"'”’)]*$", t["s"]) is not None
        if (end and size >= 160) or size >= limit and (t["s"].endswith(",") or end) or size >= limit + 120:
            chunks.append(cur); cur, size = [], 0
    if cur:
        chunks.append(cur)
    return chunks
