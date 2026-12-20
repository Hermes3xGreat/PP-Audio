"""Build speakers/<key>.json for narrated dialogues (replies on their own unlabelled lines).
Rules per line: 'said Name' / 'Name said' -> Name; 'I said' -> narrator; 'he said' -> current interlocutor;
no tag -> the other party of the previous line. Labelled lines ('Name:') keep their label.
Usage: python tools/attribute_narrated.py <key> [--show N]"""
import sys, os, re, json, collections
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books, speech, render

CFG = {   # narrator = who says "I said"; principal = the usual partner in alternation (Socrates)
 "chrm-b":  dict(narrator="Socrates", principal="Socrates", persons=["Critias","Charmides","Chaerephon"], other="Chaerephon"),
 "lysis-b": dict(narrator="Socrates", principal="Socrates", persons=["Hippothales","Lysis","Menexenus","Ctesippus","Miccus"], other="Hippothales"),
 "euthy-b": dict(narrator="Socrates", principal="Socrates", persons=["Euthydemus","Dionysodorus","Cleinias","Ctesippus","Crito"], other="Euthydemus"),
 "prot-b":  dict(narrator="Socrates", principal="Socrates", persons=["Protagoras","Hippocrates","Prodicus","Hippias","Alcibiades","Callias","Critias"], other="Hippocrates"),
 "phae-b":  dict(pron="alt", narrator="Phaedo",   principal="Socrates", persons=["Cebes","Simmias","Crito","Apollodorus","Phaedo","Echecrates"], other="Cebes"),
 "symp-b":  dict(pron="alt", stick=True, narrator="Apollodorus", principal="Socrates", persons=["Phaedrus","Pausanias","Eryximachus","Aristophanes","Agathon","Alcibiades","Aristodemus","Diotima","Glaucon"], other="Agathon"),
 "rivals":  dict(narrator="Socrates", principal="Socrates", persons=["Scholar","Athlete"], other="Scholar"),
 "rep-b":   dict(narrator="Socrates", principal="Socrates", persons=["Glaucon","Adeimantus","Polemarchus","Cephalus","Thrasymachus","Cleitophon","Niceratus"], other="Glaucon"),
}
VERBS = r"(?:said|replied|answered|rejoined|asked|cried|exclaimed|added|continued|remarked|interposed|returned|observed|retorted|inquired|interrupted|assented|agreed|responded|rejoined|laughed|began|proceeded|insisted|whispered|shouted)"
def mk(names): return "|".join(re.escape(n) for n in names)

def attribute(key, show=0):
    cfg = CFG[key]; parts = books.parts(key); allowed = render.allowed_speakers(key, parts)
    names = set(cfg["persons"]) | {cfg["narrator"], cfg["principal"]} | allowed
    N = mk(sorted(names, key=len, reverse=True))
    t_after = re.compile(r"\b%s\s+(?:\w+ly\s+|laughing\s+|smiling\s+)?(%s)\b" % (VERBS, N))
    t_before = re.compile(r"\b(%s)\s+(?:\w+ly\s+)?%s\b" % (N, VERBS))
    first = re.compile(r"\bI\s+(?:\w+ly\s+)?%s\b" % VERBS)
    pron = re.compile(r"\b(?:he|she|they|the\s+\w+)\s+(?:\w+ly\s+)?%s\b|\b%s\s+(?:he|she|the\s+\w+)\b" % (VERBS, VERBS))
    lines = [ln for p in parts for ln in p["lines"]]
    out, why = {}, {}; prev = None; prev_text = ""; other = cfg["other"]; cur = None
    for ln in lines:
        sp, toks = speech.analyse(ln["html"], allowed)
        text = " ".join(t["s"] for t in toks if t["s"])
        if not text: prev = prev; continue
        i = ln["i"]
        if sp:
            who, r = sp, "label"; cur = sp
        else:
            head = text[:140]
            m = t_after.search(head) or t_before.search(head)
            if m:                      who, r = m.group(1), "tag"
            elif first.search(head):   who, r = cfg["narrator"], "I-said"
            elif pron.search(head):
                if cfg.get("pron") == "alt": who = other if prev in (cfg["principal"], cfg["narrator"]) else cfg["principal"]
                else: who = other
                r = "he-said"
            elif cfg.get("stick") and not (prev_text.rstrip().endswith("?") or len(text) < 120):
                who, r = (prev or cfg["narrator"]), "stick"
            else:
                who = other if prev in (cfg["principal"], cfg["narrator"]) else cfg["principal"]; r = "alternate"
        if who not in (cfg["principal"], cfg["narrator"]): other = who
        elif r != "label":                       # the narrator names who he is speaking to -> that person answers next
            mm = re.search(r"\b(%s)\b" % mk(sorted(cfg["persons"], key=len, reverse=True)), text[:160])
            if mm and mm.group(1) not in (cfg["narrator"], cfg["principal"]) and not t_before.match(text[mm.start():]): other = mm.group(1)
        if who == cfg["narrator"] and cfg["narrator"] != cfg["principal"] and r == "alternate": who = cfg["principal"]
        out[i] = who; why[i] = r; prev = who; prev_text = text
    return out, why, lines

def main():
    key = sys.argv[1]; show = int(sys.argv[sys.argv.index("--show") + 1]) if "--show" in sys.argv else 0
    out, why, lines = attribute(key)
    c = collections.Counter(out.values()); w = collections.Counter(why.values())
    print(key, "speakers:", dict(c)); print("   by rule:", dict(w))
    # anchor-parity diagnostic: two tagged lines by the same two parties must be separated by the right parity
    idx = [i for i in out if why[i] in ("tag", "label", "I-said")]; bad = 0
    for a, b in zip(idx, idx[1:]):
        n = sum(1 for x in out if a < x <= b)
        same = out[a] == out[b]
        if (n % 2 == 1 and same) or (n % 2 == 0 and not same): bad += 1
    print("   anchor-parity conflicts:", bad, "of", max(len(idx) - 1, 1))
    json.dump({"work": key, "reviewed": False, "note": "generated by tools/attribute_narrated.py; edit line->speaker to correct; set reviewed:true after listening",
               "lines": {str(k): v for k, v in out.items()}}, open(os.path.join(os.path.dirname(__file__), "..", "speakers", key + ".json"), "w"), indent=0)
    if show:
        byi = {ln["i"]: ln for ln in lines}
        for i in sorted(out)[:show]:
            print(f"  {i:4d} {out[i]:12s} {why[i]:9s} {speech.plain(byi[i]['html'])[:80]}")
if __name__ == "__main__": main()
