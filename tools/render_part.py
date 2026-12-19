"""python tools/render_part.py <work-key> <part-index|all> [--limit-lines N] [--out out]"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books, render, r2

ap = argparse.ArgumentParser()
ap.add_argument("key"); ap.add_argument("part", default="all")
ap.add_argument("--limit-lines", type=int, default=0); ap.add_argument("--out", default="out")
ap.add_argument("--lines", default="", help="lo:hi - render only these lines into the cache, no assembly")
ap.add_argument("--allow-unreviewed", action="store_true", help="skip the speaker audit (tests only)")
ap.add_argument("--segment", type=int, default=0, help="render in child processes of N lines (bounds memory, resumable)")
a = ap.parse_args()

if not a.allow_unreviewed:                      # speaker gate: a dialogue never renders with unaccounted-for speakers
    sys.path.insert(0, os.path.dirname(__file__))
    import audit_speakers
    if audit_speakers.main([a.key]):
        sys.exit("STOP: %s has unlabelled replies and no speakers/%s.json. Map them first (see tools/audit_speakers.py)." % (a.key, a.key))
parts = books.parts(a.key)
want = range(len(parts)) if a.part == "all" else [int(a.part)]
os.makedirs(a.out, exist_ok=True)
import subprocess
def run_segments(pi, n_lines):
    for lo in range(0, n_lines, a.segment):
        subprocess.run([sys.executable, __file__, a.key, str(pi), "--lines", f"{lo}:{lo+a.segment}"], check=True)
if a.lines:
    lo, hi = map(int, a.lines.split(":"))
    eng = render.Engine(); pi = int(a.part)
    render.render_part(eng, a.key, pi, parts[pi], parts, lo, hi, assemble=False)
    sys.exit(0)
if a.segment:
    for pi in want:
        run_segments(pi, len(parts[pi]["lines"]))
eng = None if a.segment else render.Engine()
for pi in want:
    part = dict(parts[pi])
    if a.limit_lines:
        part["lines"] = part["lines"][:a.limit_lines]
    t0 = time.time()
    wav, tim = render.render_part(eng or render.Engine(), a.key, pi, part, parts)
    stem = f"{a.key}" + (f"-{pi+1}" if len(parts) > 1 else "")
    m4a, js = os.path.join(a.out, stem + ".m4a"), os.path.join(a.out, stem + ".json")
    render.encode_m4a(wav, m4a)
    json.dump(tim, open(js, "w"), separators=(",", ":"))
    print(f"{stem}: {tim['dur']/3600000:.2f} h audio in {(time.time()-t0)/60:.1f} min, misaligned chunks {tim['misaligned_chunks']}", flush=True)
    if r2.enabled():
        for f in (m4a, js):
            r2.upload(f, f"audio/jowett/{os.path.basename(f)}")
        print("uploaded", stem, flush=True)
    elif os.environ.get("GITHUB_ACTIONS"):
        missing = [k for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET") if not os.environ.get(k)]
        raise SystemExit("NOT UPLOADED: these repository secrets are empty or missing: " + ", ".join(missing))
