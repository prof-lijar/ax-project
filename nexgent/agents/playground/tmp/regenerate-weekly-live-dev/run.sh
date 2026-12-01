#!/usr/bin/env bash
set -euo pipefail
script_dir=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
exec "$script_dir/../../../.venv/bin/python" "$script_dir/run.py" \
  --week-start 2026-11-16 --apply --sudo-docker "$@"
