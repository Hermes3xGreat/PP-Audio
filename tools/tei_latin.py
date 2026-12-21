"""Perseus TEI Latin (Oxford Classical Texts, CC BY-SA 4.0) -> {parts:[{title, paras:[{n, text}]}]}"""
import re, sys, json, html
def clean(x):
    for t in ("note", "del", "rdg", "abbr", "pb"):
        x = re.sub(rf"<{t}\b[^>]*/>", "", x); x = re.sub(rf"<{t}\b[^>]*>.*?</{t}>", "", x, flags=re.S)
    x = re.sub(r"<milestone[^>]*/>", "", x); x = re.sub(r"<[^>]+>", "", x)
    x = html.unescape(x); x = re.sub(r"\s+", " ", x).strip()
    return x
def parse(path, part_subtype):
    s = open(path, encoding="utf8").read(); s = s[s.index("<body"):]
    pieces = re.split(r'(?=<div type="textpart"(?=[^>]*subtype="%s"))' % part_subtype, s)[1:]
    parts = []
    for pc in pieces:
        h = re.search(r"<head[^>]*>(.*?)</head>", pc, re.S); title = clean(h.group(1)) if h else ""
        paras = []
        for m in re.finditer(r'<div type="textpart"(?=[^>]*subtype="section")[^>]*?\bn="(\d+)"[^>]*>(.*?)(?=<div type="textpart"|\Z)', pc, re.S):
            t = clean(m.group(2))
            if t: paras.append({"n": m.group(1), "text": t})
        parts.append({"title": title, "paras": paras})
    return parts
if __name__ == "__main__":
    P = sys.argv[1]; sub = sys.argv[2]; out = sys.argv[3]
    parts = parse(P, sub); json.dump(parts, open(out, "w"), ensure_ascii=False, indent=1)
    for p in parts: print(p["title"], len(p["paras"]), sum(len(q["text"].split()) for q in p["paras"]))
