"""Holds a lock file until standard input closes, and prints a line once it has the lock. A check that stops in
any way closes that input, and then the next check can start.

Usage: `alone.py <lock file>`
"""

import sys

from filelock import FileLock

if __name__ == "__main__":
    with FileLock(sys.argv[1]):
        print("locked", flush=True)
        sys.stdin.read()
