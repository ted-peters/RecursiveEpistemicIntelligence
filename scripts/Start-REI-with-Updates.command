#!/bin/bash
# Start the installed Git checkout after a verified fast-forward.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
exec /bin/bash "$here/Update-REI.command" --start
