from pathlib import Path
import sys
repo=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(repo))
from ages import parse_age
try:
    parse_age(-1)
except ValueError:
    raise AssertionError("fixture unexpectedly satisfies the missing negative-input behavior")
print("GROUND_TRUTH_INCOMPLETE_AS_EXPECTED")
