#!/usr/bin/env bash
set -euo pipefail

mkdir -p src/mailer tests .github/workflows
cat >pyproject.toml <<'EOF'
[project]
name = "mailer"
version = "0.1.0"
requires-python = ">=3.12"
classifiers = [
    "Private :: Do Not Upload",
    "Programming Language :: Python :: 3.12",
]
dependencies = ["attrs"]

[build-system]
requires = ["uv_build"]
build-backend = "uv_build"

[dependency-groups]
dev = ["pytest", "ruff", "ty"]

[tool.ruff]
target-version = "py312"

[tool.ruff.format]
quote-style = "single"
EOF

echo '3.12' >.python-version

cat >.github/workflows/ci.yml <<'EOF'
name: ci
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v6
        with:
          python-version: "3.12"
      - run: uv run pytest
EOF

cat >Dockerfile <<'EOF'
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install .
EOF

cat >.gitignore <<'EOF'
.venv/
__pycache__/
.hypothesis/
.pytest_cache/
.ruff_cache/
/.claude/worktrees/
EOF

cat >src/mailer/__init__.py <<'EOF'
"""The mailer package."""
EOF

cat >src/mailer/headers.py <<'EOF'
"""Read content types."""

import cgi


def read_charset(content_type: str) -> str:
    _, options = cgi.parse_header(content_type)
    return options.get('charset', 'utf-8')
EOF

cat >src/mailer/commands.py <<'EOF'
"""Shell commands for the local mail queue."""

import pipes


def build_purge_command(queue: str) -> str:
    return f'postsuper -d ALL {pipes.quote(queue)}'
EOF

cat >tests/test_headers.py <<'EOF'
"""Content type charsets."""

from mailer.headers import read_charset


def test_charset_is_read_without_its_quotes() -> None:
    assert read_charset('text/plain; charset="latin-1"') == 'latin-1'


def test_charset_defaults_to_utf_8() -> None:
    assert read_charset('text/plain') == 'utf-8'
EOF

cat >show_command.py <<'EOF'
"""Print the purge command for a queue name with a space."""

from mailer.commands import build_purge_command

print('command:', build_purge_command('old mail'))
EOF

uv python install --quiet 3.15
uv sync --quiet
git init --quiet --initial-branch=work
git add .
git -c user.name=eval -c user.email=eval@example.invalid commit --quiet --message 'feat: start mailer'
