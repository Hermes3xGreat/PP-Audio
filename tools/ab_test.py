"""A/B the short-reply fix: python tools/ab_test.py <work> <first-line> <n-lines> <out-dir>"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books, render
key, s0, n, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
os.makedirs(out, exist_ok=True)
parts = books.parts(key); part = dict(parts[0]); part["lines"] = part["lines"][s0:s0 + n]
eng = render.Engine()
for tag, flag in (("A-alone", "0"), ("B-with-context", "1")):
    os.environ["PP_CTX"] = flag
    wav, tim = render.render_part(eng, key, 0, part, parts)
    p = os.path.join(out, f"{key}-{tag}.m4a"); render.encode_m4a(wav, p, 64)
    print(tag, round(tim["dur"] / 1000, 1), "s misaligned", tim["misaligned_chunks"], flush=True)
