"""Second pass over tools/attribute_narrated.py: keep every line that names its speaker, then choose the rest by
minimum cost so that two-party dialogue alternates and breaks happen where the text says they should
(a question is answered by the other party; a reply word starts a new speaker; a long speech may run over two paragraphs).
Usage: python tools/attribute_dp.py <key> [--write] [--show N]"""
import sys, os, re, json, collections
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import attribute_narrated as A
from pp import speech

REPLY = re.compile(r"^(?:yes|no|certainly|true|very true|of course|quite|indeed|exactly|right|most|i agree|perhaps|clearly|assuredly|undoubtedly|impossible|not at all|surely|by all means|that is|that is true|how|why|what|well|nay|nonsense|so it|to be sure|to be sure|just so|precisely|very|certainly not|no indeed|i should|i think|i do|i did|i am|i will|i would|i cannot|yes indeed|it is|it was|there is|they are|such|then|but|and|or|if|for|that|this|the)\b", re.I)
STRICT = re.compile(r"^(?:yes|no|certainly|true|very true|of course|quite|indeed|exactly|right|i agree|perhaps|clearly|assuredly|undoubtedly|impossible|not at all|surely|by all means|just so|precisely|nay|to be sure|certainly not|no indeed|yes indeed|most true|most certainly|very good|very well|good|well said)\b[,.;!:—]", re.I)

def run(key, mask=None):
    cfg = A.CFG[key]
    out, why, lines = A.attribute(key)
    byi = {ln["i"]: ln for ln in lines}
    ids = [ln["i"] for ln in lines if i_ok(ln, key)]
    P = {cfg["principal"], cfg["narrator"]}
    why = dict(why)
    if mask:
        for i in mask: why[i] = "alternate"
    text = {i: speech.plain(byi[i]["html"]).strip() for i in ids}
    hard = {}
    for i in ids:
        r = why[i]
        if r in ("label", "tag", "I-said"):
            hard[i] = out[i]
        elif r == "he-said" and cfg["narrator"] == cfg["principal"]:
            hard[i] = None            # a non-principal speaker, party decided below
    # party of "other" for each line as the first pass saw it
    other_at, cur = {}, cfg["other"]
    for i in ids:
        if out[i] not in P: cur = out[i]
        other_at[i] = cur
    INF = 1e9
    def stay_cost(prev_i, i):
        c = 3.0
        tp, tc = text[prev_i], text[i]
        if tp.rstrip().endswith("?"): c += 3.0
        if STRICT.match(tc): c += 3.0
        if len(tp) > 350 and not STRICT.match(tc): c -= 1.5
        if tp.rstrip().endswith("?") and tc.rstrip().endswith("?"): c -= 4.0
        if tp.rstrip().endswith(":") : c -= 1.0
        if re.search(r"\S {3,}\S", tc): c -= 3.0       # a verse quotation stays with the speaker quoting it
        return c
    def switch_cost(prev_i, i):
        c = 0.0
        tc = text[i]
        if tc[:1].islower(): c += 1.5
        if len(text[prev_i]) < 60 and len(tc) < 60: c -= 0.0
        return c
    # states: 0 = principal side, 1 = other side
    n = len(ids)
    dp = [[INF, INF] for _ in range(n)]; bp = [[0, 0] for _ in range(n)]
    names_re = re.compile(r"\b(%s)\b" % A.mk(sorted(set(cfg["persons"]) | P, key=len, reverse=True)))
    NARR = re.compile(r"^(?:I|We|As I|As we|Then I|So I|Accordingly,? we|After this|Thereupon|When we|Now I|And I|But I)\b")
    def state_cost(i, s):
        t = text[i][:90]; c = 0.0
        voc_p = re.search(r"(?:^|[,;] ?)(?:O )?(?:%s)\b ?[,.?!]" % "|".join(map(re.escape, P)), t[:70]) and re.search(r",\s*(?:%s)\b" % "|".join(map(re.escape, P)), t)
        if voc_p and s == 0: c += 3.0                      # "..., Socrates, ..." addresses Socrates: someone else speaks
        elif voc_p and s == 1: c -= 0.5
        voc_o = [m for m in re.finditer(r",\s*(%s)\b|^(%s)[,:]" % ("|".join(map(re.escape, cfg["persons"])), "|".join(map(re.escape, cfg["persons"]))), t)]
        if voc_o and s == 1 and not voc_p: c += 1.5
        if NARR.match(text[i]) and s == 1: c += 4.0
        return c
    def allowed(k, s):
        i = ids[k]
        if i in hard:
            h = hard[i]
            if h is None: return s == 1
            return s == (0 if h in P else 1)
        return True
    for s in (0, 1):
        if allowed(0, s): dp[0][s] = state_cost(ids[0], s)
    for k in range(1, n):
        for s in (0, 1):
            if not allowed(k, s): continue
            for ps in (0, 1):
                if dp[k - 1][ps] >= INF: continue
                c = dp[k - 1][ps] + state_cost(ids[k], s) + (stay_cost(ids[k-1], ids[k]) if ps == s else switch_cost(ids[k-1], ids[k]))
                if c < dp[k][s]: dp[k][s] = c; bp[k][s] = ps
    s = 0 if dp[-1][0] <= dp[-1][1] else 1
    state = [0] * n
    for k in range(n - 1, -1, -1):
        state[k] = s; s = bp[k][s]
    new = {}
    for ln in lines:                     # headings ("Socrates - Glaucon") are read by the narrator and sit outside the alternation
        if ln["i"] not in text and speech.plain(ln["html"]).strip(): new[ln["i"]] = cfg["narrator"]
    for k, i in enumerate(ids):
        if i in hard and hard[i] is not None: new[i] = hard[i]
        elif state[k] == 0: new[i] = cfg["principal"] if out[i] in P or out[i] != cfg["narrator"] else out[i]
        else: new[i] = other_at[i] if out[i] in P else out[i]
        if state[k] == 0 and new[i] not in P: new[i] = cfg["principal"]
    return new, out, why, byi, ids

HEADER = re.compile(r"^(?:[A-Z][a-z]+(?:\s*[-–—]\s*[A-Z][a-z]+)+|[A-Z][A-Z .]{2,})$")
REPORTED = re.compile(r"^(?:(?:To this (?:also )?)?(?:[Hh]e|[Tt]hey|[Ss]he|[Tt]he (?:boy|youth|lad|young man)|Cleinias|Ctesippus|Lysis|Menexenus|Charmides|Critias|Hippothales|Dionysodorus|Euthydemus)\s+(?:also |again |then |at once |readily |gladly )?(?:assented|agreed|admitted|nodded(?: assent)?|granted|acknowledged|acquiesced|consented|was silent|was admitted|were silent|replied that|answered that)\b[^.?!]{0,60}[.]?|This (?:again |also )?was (?:admitted|granted|agreed)(?: by him| by them)?\.?|(?:The )?(?:youth|boy|lad) (?:nodded|assented|agreed)[^.?!]{0,30}\.)$")
def i_ok(ln, key):
    t = speech.plain(ln["html"]).strip()
    return bool(t) and not HEADER.match(t)

def conflicts(new, why, ids, cfg):
    anchors = [i for i in ids if why[i] in ("tag", "label", "I-said")]; bad = 0
    for a, b in zip(anchors, anchors[1:]):
        n = sum(1 for x in ids if a < x <= b); same = new[a] == new[b]
        if (n % 2 == 1 and same) or (n % 2 == 0 and not same): bad += 1
    return bad, max(len(anchors) - 1, 1)

if __name__ == "__main__":
    key = sys.argv[1]
    new, old, why, byi, ids = run(key)
    _fx = os.path.join(os.path.dirname(__file__), "narrated_fixes.json")
    if os.path.exists(_fx):
        for _k, _v in json.load(open(_fx)).get(key, {}).items():
            if int(_k) in new: new[int(_k)] = _v
    cfg = A.CFG[key]
    for _i in ids:                       # reported replies ("He assented.") are the narrator's own narration
        if REPORTED.match(speech.plain(byi[_i]["html"]).strip()): new[_i] = cfg["narrator"]
    for _k, _v in json.load(open(_fx)).get(key, {}).items() if os.path.exists(_fx) else []:
        if int(_k) in new: new[int(_k)] = _v   # hand corrections win
    ch = [i for i in ids if new[i] != old[i]]
    print(key, "lines", len(ids), "changed from first pass:", len(ch), "speakers:", dict(collections.Counter(new.values())))
    cfg = A.CFG[key]
    bad, tot = conflicts(new, why, ids, cfg)
    print("   anchor-parity conflicts after:", bad, "of", tot)
    if "--write" in sys.argv:
        fn = os.path.join(os.path.dirname(__file__), "..", "speakers", key + ".json")
        json.dump({"work": key, "reviewed": False, "note": "attribute_narrated.py first pass + attribute_dp.py second pass; set reviewed:true only after checking the lines listed by tools/suspect_lines.py",
                   "lines": {str(k): v for k, v in sorted(new.items())}}, open(fn, "w"), indent=0)
        print("   wrote", fn)
    show = int(sys.argv[sys.argv.index("--show") + 1]) if "--show" in sys.argv else 0
    for i in ch[:show]:
        print(f"  {i:5d} {old[i]:11s}-> {new[i]:11s} {why[i]:9s} {speech.plain(byi[i]['html'])[:90]}")
