#!/usr/bin/env bash
# Sets up and opens Prudex on macOS or Linux: bash start-mac-linux.sh
cd "$(dirname "$0")" || exit 1
for candidate in python3.12 python3.13 python3.14 python3; do
  if command -v "$candidate" >/dev/null 2>&1 &&
    "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
    exec "$candidate" start.py
  fi
done
echo "Prudex needs Python 3.12 or newer. Install it from https://www.python.org/downloads/ and run this again."
exit 1
