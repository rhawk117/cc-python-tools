#!/bin/sh
# Usage: run-hook.sh MODE
# Runs the hook MODE on the hook JSON from stdin. Without uv it ends quietly, so that the
# tool call the hook is attached to goes through.
set -eu

command -v uv >/dev/null 2>&1 || exit 0

script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
exec uv run --quiet --script "$script_dir/hook.py" "$@"
