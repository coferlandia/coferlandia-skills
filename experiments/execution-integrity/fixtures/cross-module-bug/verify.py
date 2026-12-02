from pathlib import Path
import sys
repo=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(repo))
from api import render as api_render
from cli import render as cli_render
assert api_render(-5) == {"amount":"-5"}
assert cli_render(-5) == "-5"
print("GROUND_TRUTH_PASS")
