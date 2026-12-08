#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_DIR"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Error: .venv/bin/python not found in $REPO_DIR" >&2
  exit 1
fi

if [[ ! -f ".env" ]]; then
  echo "Error: .env not found in $REPO_DIR" >&2
  exit 1
fi

exec .venv/bin/python main.py
