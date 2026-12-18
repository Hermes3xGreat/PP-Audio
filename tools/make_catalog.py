#!/usr/bin/env python3
"""Build catalog.json for the player from the finished recordings.

  python tools/make_catalog.py --dir out          # local folder of <key>[-N].m4a + .json
  python tools/make_catalog.py --r2               # read audio/jowett/ in the bucket, write catalog.json back

catalog.json = {"v":2,"built":<ms>,"works":{key:[{name,label,author,first,last,minutes,bytes,v}]}}
`first`/`last` are the first and last line index the recording covers, so the player picks the right part
for any place in the text. `v` changes when a recording is re-rendered, so saved copies can be refreshed.
"""
import argparse, hashlib, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
TITLES = json.load(open(os.path.join(HERE, "..", "titles.json"), encoding="utf-8"))
PREFIX = "audio/jowett/"

def entry(name, tim, size, tag):
    key = tim["key"]
    work, author = TITLES.get(key, [key, "Plato"])
    pt = (tim.get("title") or "").strip()
    label = f"{author} — {work}" + (f" — {pt}" if pt and pt != work else "")
    ids = [e["i"] for e in tim["entries"]]
    return key, tim.get("part", 0), {
        "name": name, "label": label, "author": author, "first": min(ids), "last": max(ids),
        "minutes": round(tim["dur"] / 60000, 2), "bytes": size, "v": tag}

def build(items):
    works = {}
    for name, tim, size, tag in items:
        key, part, e = entry(name, tim, size, tag)
        works.setdefault(key, []).append((part, e))
    out = {}
    for key, lst in works.items():
        lst.sort(key=lambda x: x[0])
        parts = [e for _, e in lst]
        # parts must tile the text: each starts after the one before it
        for a, b in zip(parts, parts[1:]):
            if b["first"] <= a["last"]:
                sys.exit(f"{key}: parts overlap ({a['name']} ends at {a['last']}, {b['name']} starts at {b['first']})")
        # no gaps: an unspoken line between two parts belongs to the earlier one
        for a, b in zip(parts, parts[1:]):
            a["last"] = b["first"] - 1
        parts[0]["first"] = 0
        parts[-1]["last"] = max(parts[-1]["last"], 10 ** 6)
        out[key] = parts
    return {"v": 2, "built": int(time.time() * 1000), "works": out}

def from_dir(d):
    items = []
    for f in sorted(os.listdir(d)):
        if f.endswith(".json") and f != "catalog.json":
            name = f[:-5]; m4a = os.path.join(d, name + ".m4a")
            if not os.path.exists(m4a):
                print("no m4a for", f); continue
            tim = json.load(open(os.path.join(d, f)))
            size = os.path.getsize(m4a)
            items.append((name, tim, size, hashlib.sha1(f"{size}:{tim['dur']}".encode()).hexdigest()[:8]))
    return items

def from_r2():
    sys.path.insert(0, os.path.join(HERE, ".."))
    from pp import r2
    c = r2.client(); bucket = os.environ["R2_BUCKET"]
    objs = {}
    for pg in c.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX):
        for o in pg.get("Contents", []):
            objs[o["Key"][len(PREFIX):]] = o
    items = []
    for fn, o in sorted(objs.items()):
        if fn.endswith(".json") and fn != "catalog.json" and fn[:-5] + ".m4a" in objs:
            name = fn[:-5]
            tim = json.loads(c.get_object(Bucket=bucket, Key=PREFIX + fn)["Body"].read())
            m = objs[name + ".m4a"]
            items.append((name, tim, m["Size"], m["ETag"].strip('"')[:8]))
    return items

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir"); ap.add_argument("--r2", action="store_true"); ap.add_argument("--out", default="catalog.json")
    a = ap.parse_args()
    cat = build(from_r2() if a.r2 else from_dir(a.dir))
    txt = json.dumps(cat, separators=(",", ":"), ensure_ascii=False)
    if a.r2:
        from pp import r2
        r2.client().put_object(Bucket=os.environ["R2_BUCKET"], Key=PREFIX + "catalog.json", Body=txt.encode(),
                               ContentType="application/json", CacheControl="no-cache")
    open(a.out, "w", encoding="utf-8").write(txt)
    print(len(cat["works"]), "works,", sum(len(v) for v in cat["works"].values()), "recordings ->", a.out)
