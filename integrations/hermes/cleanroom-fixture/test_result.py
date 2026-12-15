#!/usr/bin/env python3
"""
Test that result.txt contains exactly 'CLEANROOM_OK\\n' (13 bytes).
Uses only Python standard library.
"""
import sys
from pathlib import Path


def main() -> int:
    result_path = Path(__file__).parent / "result.txt"
    
    if not result_path.exists():
        print(f"FAIL: {result_path} does not exist", file=sys.stderr)
        return 1
    
    content = result_path.read_bytes()
    expected = b"CLEANROOM_OK\n"
    
    if content != expected:
        print(f"FAIL: content mismatch", file=sys.stderr)
        print(f"  Expected: {expected!r} ({len(expected)} bytes)", file=sys.stderr)
        print(f"  Got:      {content!r} ({len(content)} bytes)", file=sys.stderr)
        return 1
    
    print("PASS: result.txt contains exactly 'CLEANROOM_OK\\n'")
    return 0


if __name__ == "__main__":
    sys.exit(main())