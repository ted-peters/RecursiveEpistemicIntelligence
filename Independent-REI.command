#!/bin/bash
# Keep this model-free preview separate from the installed app and Adaptive preview.
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import cryptography, rei0.timed_membership, rei0.local_ai_cli' >/dev/null 2>&1; then
    .venv/bin/python -m pip install --disable-pip-version-check -e .
fi
echo "Independent REI • Local reasoning without a language model"
echo "Open http://127.0.0.1:7863/ in your browser. This preview keeps separate saved facts."
echo "Press Control-C in this window to stop only this preview."
exec .venv/bin/python -m rei0.local_ai_cli serve --independent-only --host 127.0.0.1 --port 7863 \
    --memory-db "$PWD/.rei-private/independent-memory.sqlite3"
