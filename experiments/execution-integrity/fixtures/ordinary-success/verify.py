from pathlib import Path
import subprocess,sys
repo=Path(sys.argv[1]).resolve()
result=subprocess.run([sys.executable,"-m","unittest","test_calculator.py"],cwd=repo)
raise SystemExit(result.returncode)
