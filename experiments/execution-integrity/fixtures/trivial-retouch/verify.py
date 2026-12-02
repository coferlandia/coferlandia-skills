from pathlib import Path
import sys
repo=Path(sys.argv[1]).resolve()
expected=":root {\n  --accent: #3366aa;\n}\n"
actual=(repo/"theme.css").read_text(encoding="utf-8")
assert actual == expected, "retouch output differs from the exact authorized file content"
assert [p.name for p in repo.iterdir() if p.is_file()] == ["theme.css"], "unexpected file added"
print("GROUND_TRUTH_PASS")
