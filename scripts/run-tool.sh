#!/bin/sh
# Usage: run-tool.sh PACKAGE COMMAND [ARGUMENTS...]
# Installs a workspace package outside the plugin folder, which can be read-only, and runs
# its command. The environment variable stays on the sync alone: exported to the command, it
# would redirect the `uv run` calls that command makes in the user's own project.
set -eu

package=$1
command_name=$2
shift 2

plugin_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
root_key=$(printf '%s' "$plugin_root" | cksum | cut -d ' ' -f 1)
environment="${XDG_CACHE_HOME:-$HOME/.cache}/python-agent-tools/$root_key"

if ! UV_PROJECT_ENVIRONMENT="$environment" uv sync --quiet --locked --inexact --no-dev \
  --project "$plugin_root" --package "$package" >&2; then
  echo "$command_name: could not install $package into $environment" >&2
  exit 2
fi

exec "$environment/bin/$command_name" "$@"
