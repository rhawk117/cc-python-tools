#!/usr/bin/env bash
set -euo pipefail

mkdir -p src/shipping tests .github/workflows
cat >pyproject.toml <<'EOF'
[project]
name = "shipping"
version = "0.1.0"
requires-python = ">=3.14"
classifiers = [
    "Private :: Do Not Upload",
    "Programming Language :: Python :: 3.14",
]
dependencies = ["attrs"]

[build-system]
requires = ["uv_build"]
build-backend = "uv_build"

[dependency-groups]
dev = ["pytest", "ruff", "ty"]

[tool.ruff]
target-version = "py314"

[tool.ruff.format]
quote-style = "single"
EOF

echo '3.14' >.python-version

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
          python-version: "3.14"
      - run: uv run pytest
EOF

cat >Dockerfile <<'EOF'
FROM python:3.14-slim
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

cat >src/shipping/__init__.py <<'EOF'
"""The shipping package."""
EOF

cat >src/shipping/rates.py <<'EOF'
"""Shipping rates by zone."""

from types import MappingProxyType

RATES = MappingProxyType({'domestic': 5, 'europe': 12, 'world': 20})
SURCHARGES = MappingProxyType({'fragile': 3, 'oversized': 8})


def quote(zone: str, *extras: str) -> int:
    return RATES[zone] + sum(SURCHARGES[extra] for extra in extras)
EOF

cat >tests/test_rates.py <<'EOF'
"""Shipping quotes."""

from shipping.rates import RATES, quote


def test_quote_adds_each_surcharge() -> None:
    assert quote('europe', 'fragile', 'oversized') == 23


def test_rates_offer_no_way_to_change_them() -> None:
    assert not hasattr(RATES, '__setitem__')
EOF

uv python install --quiet 3.15
uv sync --quiet
git init --quiet --initial-branch=work
git add .
git -c user.name=eval -c user.email=eval@example.invalid commit --quiet --message 'feat: start shipping'
