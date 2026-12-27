#!/bin/bash
# Start this copy, including an extracted release, without changing Git branches.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
exec /bin/bash "$here/start_rei_mac.sh"
