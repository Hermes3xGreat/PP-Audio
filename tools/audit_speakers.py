"""Speaker audit: refuse to render a dialogue whose speakers are not accounted for.
A work passes if (a) nearly every line carries a speaker label, or (b) speakers/<key>.json maps its lines
(or says {"monologue": true} after a human check). Otherwise short unlabelled lines are listed for review.
Usage: python tools/audit_speakers.py [key ...]   (exit 1 if any work needs review)"""
import os, sys, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books, speech, render

def audit(key):
    parts = books.parts(key); allowed = render.allowed_speakers(key, parts)
    fn = os.path.join(os.path.dirname(__file__), "..", "speakers", key + ".json")
    meta = json.load(open(fn)) if os.path.exists(fn) else None
    n = lab = 0; short = []
    for p in parts:
        for ln in p["lines"]:
            sp, toks = speech.analyse(ln["html"], allowed)
            txt = " ".join(t["s"] for t in toks if t["s"])
            if not txt: continue
            n += 1; lab += bool(sp)
            if not sp and len(txt) <= 90: short.append((ln["i"], txt))
    if meta and meta.get("monologue"): return "ok-monologue", n, lab, short
    if meta and meta.get("lines"):
        return ("ok-mapped" if meta.get("reviewed") else "NEEDS-REVIEW"), n, lab, ([] if meta.get("reviewed") else [(0, "map generated but not yet approved by listening (set reviewed:true in speakers/%s.json)" % key)])
    if n and lab / n >= 0.9: return "ok-labelled", n, lab, short
    if lab and len(short) <= 2: return "ok-carry", n, lab, short      # labelled speeches; unlabelled paragraphs continue the speaker
    if not short and lab == 0: return "ok-prose", n, lab, short       # no labels, no short reply lines
    return "NEEDS-REVIEW", n, lab, short

def main(keys):
    bad = 0
    for k in keys:
        st, n, lab, short = audit(k)
        print(f"{k:12s} {st:13s} lines={n:4d} labelled={lab:4d} short-unlabelled={len(short)}")
        if st == "NEEDS-REVIEW":
            bad += 1
            for i, t in short[:12]: print(f"      line {i}: {t[:80]}")
    return bad

if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:] or books.JOWETT) else 0)
