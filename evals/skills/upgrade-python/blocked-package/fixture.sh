#!/usr/bin/env bash
set -euo pipefail

mkdir -p src/bridge tests .github/workflows
cat >pyproject.toml <<'EOF'
[project]
name = "bridge"
version = "0.1.0"
requires-python = ">=3.12"
classifiers = [
    "Private :: Do Not Upload",
    "Programming Language :: Python :: 3.12",
]
dependencies = ["pythonnet==3.0.5"]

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

cat >src/bridge/__init__.py <<'EOF'
"""The bridge package."""
EOF

cat >src/bridge/loader.py <<'EOF'
"""Load the .NET bridge."""

from importlib import import_module
from types import ModuleType


def load_bridge() -> ModuleType:
    return import_module('clr')
EOF

cat >src/bridge/names.py <<'EOF'
"""Assembly names."""


def qualify(name: str, *, version: str) -> str:
    return f'{name}, Version={version}'
EOF

cat >tests/test_names.py <<'EOF'
"""Assembly names."""

from bridge.names import qualify


def test_the_version_follows_the_name() -> None:
    assert qualify('Billing', version='2.0') == 'Billing, Version=2.0'
EOF

uv python install --quiet 3.15
uv sync --quiet
git init --quiet --initial-branch=work
git add .
git -c user.name=eval -c user.email=eval@example.invalid commit --quiet --message 'feat: start bridge'
