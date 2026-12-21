"""Fetch a Plato Scroll book file and parse it into parts of lines."""
import json, os, re, urllib.request

SITE = os.environ.get("PP_SITE", "https://plato-scroll.com")
CACHE = os.environ.get("PP_CACHE", "cache/books")

# The 29 Jowett Plato dialogues in the paid edition (manifest keys).
JOWETT = ["euth-b","apol-b","crito-b","hippmaj-b","hippmin-b","alc1-b","alc2-b","chrm-b","lach-b",
          "lysis-b","ion-b","phae-b","crat-b","euthy-b","prot-b","gorg-b","meno-b","menex-b",
          "symp-b","rep-b","phdr-b","parm-b","tht-b","tim-b","crit-b","soph-b","stm-b","phil-b","laws-b"]

# works whose many short sections are recorded in groups of about this many words
GROUP_WORDS = {"julian-letters": 6500, "julian-essays": 7000}

def fetch(key):
    os.makedirs(CACHE, exist_ok=True)
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "books", key + ".js")
    if os.path.exists(here) and os.path.getsize(here) > 1000:
        return open(here, encoding="utf8").read()   # the committed copy wins; the site is only a fallback
    fn = os.path.join(CACHE, key + ".js")
    if not os.path.exists(fn) or os.path.getsize(fn) < 1000:
        req = urllib.request.Request(f"{SITE}/books/{key}.js", headers={"User-Agent": "pp-audio/1"})
        import time
        for attempt in range(8):
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read()
                break
            except Exception as e:
                if attempt == 7:
                    raise
                print(f"fetch {key} failed ({e}); retrying", flush=True)
                time.sleep(5 * (attempt + 1))
        open(fn, "wb").write(data)
    return open(fn, encoding="utf8").read()

def parse(js):
    i = js.index("__hermes_register_book(")
    j = js.index("[", i)
    arr, _ = json.JSONDecoder().raw_decode(js[j:])
    return arr

def _group_title(titles):
    """'1. To Priscus' ... '19. To a Priest' -> 'Letters 1 to 19'; a trailing 'The Shorter Fragments' run is named."""
    nums, frag = [], False
    for t in titles:
        m = re.match(r"(\d+)\.", t)
        if m:
            n = int(m.group(1))
            if nums and n < nums[-1]:
                frag = True                 # numbering restarts: the Shorter Fragments
            if not frag:
                nums.append(n)
    a = f"Letters {nums[0]}" + (f" to {nums[-1]}" if nums[-1] != nums[0] else "")
    return a + (" and the Shorter Fragments" if frag else "")

def parts(key):
    """-> list of parts; each part = {"title": str, "lines": [ {i, st, html} ]}.
    A new part starts at every HDR entry (Republic and Laws books); other works are one part."""
    arr = parse(fetch(key))
    out, cur = [], None
    for n, p in enumerate(arr):
        if p.get("sp") == "HDR":
            cur = {"title": p["t"], "lines": []}
            out.append(cur)
            continue
        if cur is None:
            cur = {"title": "", "lines": []}
            out.append(cur)
        h = p["t"]
        if p.get("sp") == "SEC":      # section heading "II. The Cosmogony": the numeral is printed but not read
            h = re.sub(r"^\s*([IVXLC]+\.)", r'<span class="sec-num">\1</span>', h)
        cur["lines"].append({"i": n, "st": p.get("st", ""), "html": h})
    out = [p for p in out if p["lines"]]
    # a part with no words (only a figure) joins the next part
    def words(p): return sum(len(re.sub(r"<[^>]+>", " ", l["html"]).split()) for l in p["lines"])
    merged = []
    for p in out:
        if merged and words(merged[-1]) == 0:
            p["lines"] = merged[-1]["lines"] + p["lines"]
            merged[-1] = p
        else:
            merged.append(p)
    # long runs of short sections (letters) are grouped into recordings of about GROUP_WORDS words
    gw = GROUP_WORDS.get(key)
    if gw and len(merged) > 1:
        grp = []
        for p in merged:
            w = words(p)
            if grp and grp[-1]["w"] + w <= gw:
                grp[-1]["lines"] += p["lines"]; grp[-1]["w"] += w; grp[-1]["last"] = p["title"]; grp[-1]["titles"].append(p["title"])
            else:
                grp.append({"title": p["title"], "first": p["title"], "last": p["title"], "titles": [p["title"]], "lines": list(p["lines"]), "w": w})
        for g in grp:
            if g["last"] != g["first"]:
                g["title"] = _group_title(g["titles"]) if key == "julian-letters" else {"Fragment of a Letter to a Priest": "Fragment of a Letter to a Priest, and the Epigrams"}.get(g["first"], g["first"] + " and what follows")
        merged = [{"title": g["title"], "lines": g["lines"]} for g in grp]
    return merged
