"""python tools/render_part.py <work-key> <part-index|all> [--limit-lines N] [--out out]"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books, render, r2

ap = argparse.ArgumentParser()
ap.add_argument("key"); ap.add_argument("part", default="all")
ap.add_argument("--limit-lines", type=int, default=0); ap.add_argument("--out", default="out")
a = ap.parse_args()
parts = books.parts(a.key)
want = range(len(parts)) if a.part == "all" else [int(a.part)]
eng = render.Engine()
os.makedirs(a.out, exist_ok=True)
for pi in want:
    part = dict(parts[pi])
    if a.limit_lines:
        part["lines"] = part["lines"][:a.limit_lines]
    t0 = time.time()
    wav, tim = render.render_part(eng, a.key, pi, part, parts)
    stem = f"{a.key}" + (f"-{pi+1}" if len(parts) > 1 else "")
    m4a, js = os.path.join(a.out, stem + ".m4a"), os.path.join(a.out, stem + ".json")
    render.encode_m4a(wav, m4a)
    json.dump(tim, open(js, "w"), separators=(",", ":"))
    print(f"{stem}: {tim['dur']/3600000:.2f} h audio in {(time.time()-t0)/60:.1f} min, misaligned chunks {tim['misaligned_chunks']}", flush=True)
    if r2.enabled():
        for f in (m4a, js):
            r2.upload(f, f"audio/jowett/{os.path.basename(f)}")
        print("uploaded", stem, flush=True)
