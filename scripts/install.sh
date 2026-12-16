#!/usr/bin/env bash
# Install AQAS on macOS or Linux: a Python environment in .venv and the built web app.
# Usage: scripts/install.sh [--with-transcription]
# Running it again updates an existing install.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/.venv"
EXTRAS=""

for arg in "$@"; do
  case "$arg" in
    --with-transcription) EXTRAS="[transcribe]" ;;
    -h | --help)
      echo "Usage: scripts/install.sh [--with-transcription]"
      echo "  --with-transcription  also install local Whisper to transcribe recordings"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg (try --help)" >&2
      exit 2
      ;;
  esac
done

fail() {
  echo "" >&2
  echo "AQAS could not be installed: $1" >&2
  exit 1
}

PYTHON=""
for candidate in python3.13 python3.12 python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 &&
    "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
    PYTHON="$candidate"
    break
  fi
done
[ -n "$PYTHON" ] || fail "Python 3.12 or newer is needed. Get it from https://www.python.org/downloads/"

command -v npm >/dev/null 2>&1 || fail "Node.js 20 or newer is needed. Get it from https://nodejs.org/"
node -e 'process.exit(Number(process.versions.node.split(".")[0]) < 20 ? 1 : 0)' ||
  fail "Node.js 20 or newer is needed (found $(node --version)). Get it from https://nodejs.org/"

echo "==> Setting up Python environment ($("$PYTHON" --version))"
[ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet -e "$ROOT/backend$EXTRAS"

echo "==> Building the web app (Node $(node --version))"
(cd "$ROOT/frontend" && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent)

echo ""
echo "AQAS is installed. Start it with:"
echo "  scripts/start.sh"
if [ -z "$EXTRAS" ]; then
  echo "To transcribe recordings on this computer later, run: scripts/install.sh --with-transcription"
fi
