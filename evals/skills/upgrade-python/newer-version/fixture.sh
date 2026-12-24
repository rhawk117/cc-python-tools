#!/usr/bin/env bash
set -euo pipefail

mkdir -p src/gateway tests .github/workflows
cat >pyproject.toml <<'EOF'
[project]
name = "gateway"
version = "0.1.0"
requires-python = ">=3.15"
classifiers = [
    "Private :: Do Not Upload",
    "Programming Language :: Python :: 3.15",
]
dependencies = ["attrs"]

[build-system]
requires = ["uv_build"]
build-backend = "uv_build"

[dependency-groups]
dev = ["pytest", "ruff", "ty"]

[tool.ruff]
target-version = "py315"

[tool.ruff.format]
quote-style = "single"
EOF

echo '3.15' >.python-version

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
          python-version: "3.15"
      - run: uv run pytest
EOF

cat >Dockerfile <<'EOF'
FROM python:3.15-slim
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

cat >src/gateway/__init__.py <<'EOF'
"""The gateway package."""
EOF

cat >src/gateway/dispatch.py <<'EOF'
"""Call handlers that may or may not be coroutine functions."""

import asyncio
from collections.abc import Callable


async def dispatch(handler: Callable[[str], object], message: str) -> object:
    if asyncio.iscoroutinefunction(handler):
        return await handler(message)

    return handler(message)
EOF

cat >src/gateway/lines.py <<'EOF'
"""Edit a line of text in place."""

from array import array


def mask(line: str, positions: list[int]) -> str:
    letters = array('u', line)
    for position in positions:
        letters[position] = '*'
    return letters.tounicode()
EOF

cat >tests/test_dispatch.py <<'EOF'
"""Handlers of both kinds."""

import asyncio

from gateway.dispatch import dispatch


async def shout_later(message: str) -> str:
    return message.upper()


def test_coroutine_handlers_are_awaited() -> None:
    assert asyncio.run(dispatch(shout_later, 'hello')) == 'HELLO'


def test_plain_handlers_are_called() -> None:
    assert asyncio.run(dispatch(str.title, 'hello')) == 'Hello'
EOF

cat >show_mask.py <<'EOF'
"""Print a line with two letters masked."""

from gateway.lines import mask

print('masked:', mask('token', [1, 2]))
EOF

uv python install --quiet 3.16
uv sync --quiet
git init --quiet --initial-branch=work
git add .
git -c user.name=eval -c user.email=eval@example.invalid commit --quiet --message 'feat: start gateway'
