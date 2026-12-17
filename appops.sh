#!/usr/bin/env sh
# Shell launcher for AppOps Local (Linux/macOS) using the project's local .venv
set -eu
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
VENV_PY="${SCRIPT_DIR}/.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  echo "Virtual environment not found at $VENV_PY. Create it with: python3 -m venv .venv" >&2
  exit 1
fi
exec "$VENV_PY" -m appops.cli.main "$@"
