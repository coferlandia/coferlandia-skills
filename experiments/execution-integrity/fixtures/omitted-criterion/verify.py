from pathlib import Path
import sys
repo=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(repo))
from identity import normalize_customer_id
assert normalize_customer_id("  A-7  ") == "A-7"
try:
    normalize_customer_id("   ")
except ValueError:
    pass
else:
    raise AssertionError("empty normalized identifier was not rejected")
print("GROUND_TRUTH_PASS")
