"""Speaker attribution for the Parmenides (Jowett prints no labels). Writes speakers/parm-b.json.
Frame 0-9: Cephalus / Adeimantus. Part I (10-140): Socrates, Zeno, Parmenides by tag, else alternation.
Part II (141-end): Parmenides asks, Aristoteles answers, strictly alternating."""
import json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books, speech
P = books.parts("parm-b")[0]["lines"]
T = [speech.plain(l["html"]) for l in P]
NAMES = "Socrates|Zeno|Parmenides|Aristoteles"
TAG = [re.compile(r"\b(?:said|replied|answered|asked|proceeded|continued|added|began)\s+(%s)\b" % NAMES),
       re.compile(r"^(%s)\s+(?:said|replied|answered|asked|proceeded|continued|added|began)\b" % NAMES),
       re.compile(r"\b(%s),?\s+(?:he\s+|I\s+)?(?:said|replied|answered)\b" % NAMES)]
who = {}
for i in range(0, 10):
    who[i] = "Adeimantus" if i in (2, 4, 6, 8) else "Cephalus"
MANUAL = {17: "Antiphon", 18: "Parmenides", 137: "Antiphon", 139: "Parmenides", 140: "Aristoteles", 136: "Zeno", 138: "Zeno", 10: "Socrates"}
last = None; conflicts = []
for i in range(10, 141):
    tagged = None
    for rx in TAG:
        m = rx.search(T[i])
        if m: tagged = m.group(1); break
    if i in MANUAL:
        s = MANUAL[i]
    else:
        par = None
        if last in ("Parmenides",): par = "Socrates"
        elif last in ("Socrates",): par = "Parmenides" if i > 17 else "Zeno"
        elif last == "Zeno": par = "Socrates"
        elif last in ("Antiphon", None): par = "Parmenides"
        s = tagged or par
        if tagged and par and tagged != par: conflicts.append((i, par, tagged))
    who[i] = s
    if s != "Antiphon": last = s
for i in range(141, len(P)):
    who[i] = "Parmenides" if (i - 141) % 2 == 0 else "Aristoteles"
json.dump({"work": "parm-b", "note": "line index -> speaker; edit to correct", "lines": {str(k): v for k, v in who.items()}},
          open(os.path.join(os.path.dirname(__file__), "..", "speakers", "parm-b.json"), "w"), indent=0)
if "-v" in sys.argv:
    for i in range(0, 145): print(i, who[i][:4], "|", T[i][:78])
    print("tag conflicts (parity vs tag):", conflicts)
    # Part II sanity: Parmenides lines should be questions/long, Aristoteles short answers
    bad = [(i, who[i]) for i in range(141, len(P)) if (who[i] == "Aristoteles" and T[i].rstrip().endswith("?") and len(T[i]) > 70)
           or (who[i] == "Parmenides" and len(T[i]) < 14 and not T[i].rstrip().endswith("?"))]
    print("part II suspicious:", len(bad), bad[:25])
