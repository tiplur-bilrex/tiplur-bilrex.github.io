#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${1:-4211}"

cd "$ROOT_DIR"

if [[ ! -d docs ]]; then
  echo "docs/ does not exist yet. Run 'quarto render' first." >&2
  exit 1
fi

echo "Serving static site from $ROOT_DIR/docs on http://127.0.0.1:$PORT/"
exec python3 -m http.server "$PORT" -d docs
