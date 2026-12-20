"""Build speakers/<key>.json for a work whose labels are abbreviated ("Soc.:") or partly missing.
Labelled line -> its (aliased) speaker; unlabelled line -> the previous speaker (a speech running on); lines before any
label -> the reader; OVERRIDES fix individual lines. Usage: python tools/map_labels.py <key>"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books, speech
ALIAS = {"Soc.": "Socrates", "Clin.": "Cleinias", "Axio.": "Axiochus", "Sis.": "Sisyphus"}
OVERRIDES = {"eryx": {28: "Socrates", 54: "Erasistratus", 58: "Socrates", 61: "Socrates", 62: "Prodicus", 64: "Socrates", 87: "Socrates"},
             "clit-b": {0: "Socrates", 1: "Clitophon", 2: "Socrates", 3: "Clitophon", 4: "Clitophon"}}
def build(key, reader="Socrates"):
    out, cur = {}, None
    for p in books.parts(key):
        for ln in p["lines"]:
            sp = speech.split_label(ln["html"], None)
            if sp: cur = ALIAS.get(sp, sp)
            out[ln["i"]] = cur or reader
    out.update(OVERRIDES.get(key, {}))
    return out
if __name__ == "__main__":
    key = sys.argv[1]; m = build(key)
    json.dump({"work": key, "reviewed": True, "note": "From the printed speaker labels (abbreviations expanded); unlabelled lines continue the previous speaker; a few lines fixed by hand.",
               "lines": {str(k): v for k, v in sorted(m.items())}}, open(os.path.join(os.path.dirname(__file__), "..", "speakers", key + ".json"), "w"), indent=0)
    import collections; print(key, dict(collections.Counter(m.values())))
