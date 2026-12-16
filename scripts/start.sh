#!/usr/bin/env bash
# Start AQAS and open it in the browser. Options: scripts/start.sh --help
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ ! -x "$ROOT/.venv/bin/aqas" ]; then
  echo "AQAS is not installed yet. Run scripts/install.sh first." >&2
  exit 1
fi
exec "$ROOT/.venv/bin/aqas" "$@"
