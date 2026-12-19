"""Fetch a Plato Scroll book file and parse it into parts of lines."""
import json, os, re, urllib.request

SITE = os.environ.get("PP_SITE", "https://plato-scroll.com")
CACHE = os.environ.get("PP_CACHE", "cache/books")

# The 29 Jowett Plato dialogues in the paid edition (manifest keys).
JOWETT = ["euth-b","apol-b","crito-b","hippmaj-b","hippmin-b","alc1-b","alc2-b","chrm-b","lach-b",
          "lysis-b","ion-b","phae-b","crat-b","euthy-b","prot-b","gorg-b","meno-b","menex-b",
          "symp-b","rep-b","phdr-b","parm-b","tht-b","tim-b","crit-b","soph-b","stm-b","phil-b","laws-b"]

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
        cur["lines"].append({"i": n, "st": p.get("st", ""), "html": p["t"]})
    return [p for p in out if p["lines"]]
