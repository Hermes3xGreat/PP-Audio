"""Numbered voice auditions. python tools/audition.py audition.json out/audition"""
import json, os, sys, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books, render, speech
cfg = json.load(open(sys.argv[1])); out = sys.argv[2]; os.makedirs(out, exist_ok=True)
eng = render.Engine()
def passage(key, n_chars):
    html = books.parts(key)[0]["lines"][0]["html"]
    sp, toks = speech.analyse(html, set())
    t = " ".join(x["s"] for x in toks if x["s"])
    cut = t[:n_chars]; m = list(re.finditer(r"[.?!]\s", cut))
    return cut[: m[-1].end()] if m else cut
for s in cfg["samples"]:
    text = s.get("text") or passage(s["work"], s.get("chars", 560))
    a, _ = eng.say(text, s["voice"], s.get("speed", 0.92))
    a = render.pitch_shift(a, s.get("pitch", 0))
    render.encode_m4a(a, os.path.join(out, f"{s['id']}.m4a"), 64)
    print(s["id"], round(len(a) / 24000, 1), "s", flush=True)
