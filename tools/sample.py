"""Render a slice with the full cast: python tools/sample.py <work> <first-line> <n> <out.m4a>"""
import os, sys, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books, render
key, s0, n, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
parts = books.parts(key); part = dict(parts[0]); part["lines"] = part["lines"][s0:s0 + n]
wav, tim = render.render_part(render.Engine(), key, 0, part, parts)
render.encode_m4a(wav, out, 64)
print(out, round(tim["dur"] / 1000, 1), "s", tim["voices"], "misaligned", tim["misaligned_chunks"])
