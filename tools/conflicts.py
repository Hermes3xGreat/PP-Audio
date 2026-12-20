"""Print regions of a generated speaker map where two explicit anchors disagree with simple alternation."""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import attribute_narrated as A
from pp import speech
key = sys.argv[1]; frm = int(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else 0
mx = int(sys.argv[sys.argv.index("--max") + 1]) if "--max" in sys.argv else 99
out, why, lines = A.attribute(key); byi = {ln["i"]: ln for ln in lines}
fx = os.path.join(os.path.dirname(__file__), "narrated_fixes.json")
fixes = json.load(open(fx)).get(key, {}) if os.path.exists(fx) else {}
for k, v in fixes.items(): out[int(k)] = v
ids = sorted(out); idx = [i for i in ids if why[i] in ("tag", "label", "I-said")]; shown = 0
for a, b in zip(idx, idx[1:]):
    n = sum(1 for x in ids if a < x <= b); same = out[a] == out[b]
    if ((n % 2 == 1 and same) or (n % 2 == 0 and not same)) and a >= frm:
        shown += 1
        if shown > mx: break
        print(f"=== {a}..{b}")
        for i in [x for x in ids if a <= x <= b][:14]:
            print(f"  {i:5d} {out[i][:11]:11s}{why[i][:6]:6s} {speech.plain(byi[i]['html'])[:118].strip()}")
