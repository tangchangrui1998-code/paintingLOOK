#!/bin/zsh
cd "$(dirname "$0")" || exit 1
if [[ ! -f reports/index.html ]]; then python3 -B radar.py render || exit 1; fi
exec python3 -B serve.py --open
