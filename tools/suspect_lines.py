"""List lines of a narrated dialogue whose speaker looks doubtful, with context, for checking before reviewed:true.
Usage: python tools/suspect_lines.py <key> [--context 1] [--max 80] [--from N]"""
import sys, os, re, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import attribute_dp as D, attribute_narrated as A
from pp import speech

def suspects(key):
    new, old, why, byi, ids = D.run(key)
    m = {int(k): v for k, v in json.load(open(os.path.join(os.path.dirname(__file__), "..", "speakers", key + ".json")))["lines"].items()}
    cfg = A.CFG[key]; P = {cfg["principal"], cfg["narrator"]}
    text = {i: speech.plain(byi[i]["html"]).strip() for i in ids}
    out = []
    for k, i in enumerate(ids):
        prev = ids[k - 1] if k else None; why_ = []
        w = m.get(i, new.get(i))
        if why[i] in ("label", "tag", "I-said"): continue
        if old[i] != w: why_.append("changed")
        if prev is not None and m.get(prev) == w:
            if D.STRICT.match(text[i]): why_.append("reply-word-same-speaker")
            if text[prev].rstrip().endswith("?"): why_.append("question-same-speaker")
        if re.search(r",\s*%s\b" % re.escape(w), text[i][:80]): why_.append("addresses-self")
        if why_: out.append((i, w, why_))
    return out, m, text, ids

if __name__ == "__main__":
    key = sys.argv[1]; ctx = int(sys.argv[sys.argv.index("--context") + 1]) if "--context" in sys.argv else 1
    mx = int(sys.argv[sys.argv.index("--max") + 1]) if "--max" in sys.argv else 80
    fr = int(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else 0
    out, m, text, ids = suspects(key)
    print(key, "suspect lines:", len(out))
    for i, w, why_ in [x for x in out if x[0] >= fr][:mx]:
        k = ids.index(i); print("---", i, ",".join(why_))
        for q in ids[max(0, k - ctx):k + ctx + 1]:
            print(f"  {'>' if q == i else ' '}{q:5d} {m.get(q,'?')[:11]:11s} {text[q][:115]}")
