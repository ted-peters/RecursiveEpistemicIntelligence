#!/bin/bash
# Launch the research snapshot in this folder. The installed app stays on port 7861.
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import cryptography, rei0.timed_membership, rei0.local_ai_cli' >/dev/null 2>&1; then
    .venv/bin/python -m pip install --disable-pip-version-check -e .
fi
echo "Adaptive REI • Adaptive and Independent modes"
echo "For Qwen fallback, open Ollama with qwen3:4b-instruct installed."
echo "Open http://127.0.0.1:7862/ in the same browser to use facts saved in this preview."
echo "Press Control-C in this window to stop only the preview."
exec .venv/bin/python -m rei0.local_ai_cli serve --host 127.0.0.1 --port 7862 \
    --memory-db "$PWD/.rei-private/saved-memory.sqlite3"
