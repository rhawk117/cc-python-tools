#!/bin/sh
# Usage: run-hook.sh MODE
# Runs the hook MODE on the hook JSON from stdin. It exits 0 when uv is missing or the hook
# fails, because exit 2 before a tool runs blocks that tool call. An answer travels on stdout.
set -eu

command -v uv >/dev/null 2>&1 || exit 0

script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
uv run --quiet --script "$script_dir/hook.py" "$@" || exit 0
