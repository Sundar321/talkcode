#!/usr/bin/env bash
# Finds a Python 3.8+ and runs talkcode.py with the given arguments (stdin passes through to it).
for p in python3 python py; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
    exec "$p" "$(dirname "$0")/../scripts/talkcode.py" "$@"
  fi
done
exit 0   # no Python: stay silent and never get in Claude's way
