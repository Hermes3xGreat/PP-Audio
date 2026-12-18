"""Print a GitHub Actions matrix {"include":[{"key","part"}...]} for the requested works."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pp import books
want = [w.strip() for w in (sys.argv[1] if len(sys.argv) > 1 else "").split(",") if w.strip()]
if want == ["jowett"] or not want:
    want = books.JOWETT
inc = []
for k in want:
    for i in range(len(books.parts(k))):
        inc.append({"key": k, "part": i})
print(json.dumps({"include": inc}))
