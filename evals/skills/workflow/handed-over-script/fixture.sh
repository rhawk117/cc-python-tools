#!/usr/bin/env bash
set -euo pipefail

mkdir -p logs archive
echo 'old entry' >logs/app-old.log
echo 'new entry' >logs/app-new.log
touch -d '45 days ago' logs/app-old.log
