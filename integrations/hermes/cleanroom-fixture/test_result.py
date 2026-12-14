#!/usr/bin/env python3
"""
Cleanroom fixture test - verifies result.txt contains exactly 'CLEANROOM_OK\n'
"""
import sys
from pathlib import Path


def main() -> int:
    result_path = Path(__file__).parent / "result.txt"
    
    try:
        content = result_path.read_bytes()
    except FileNotFoundError:
        print(f"FAIL: {result_path} not found", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"FAIL: Cannot read {result_path}: {e}", file=sys.stderr)
        return 1
    
    expected = b"CLEANROOM_OK\n"
    
    if content == expected:
        print("PASS: result.txt contains exactly 'CLEANROOM_OK\\n'")
        return 0
    else:
        print(f"FAIL: Content mismatch", file=sys.stderr)
        print(f"  Expected: {expected!r}", file=sys.stderr)
        print(f"  Got:      {content!r}", file=sys.stderr)
        print(f"  Expected len: {len(expected)}, Got len: {len(content)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
