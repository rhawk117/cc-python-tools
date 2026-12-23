#!/usr/bin/env bash
set -euo pipefail

mkdir -p src/pages tests
cat >pyproject.toml <<'EOF'
[project]
name = "pages"
version = "0.1.0"
requires-python = ">=3.14"

[build-system]
requires = ["uv_build"]
build-backend = "uv_build"

[dependency-groups]
dev = ["hypothesis", "pytest", "ruff", "ty"]

[tool.ruff.format]
quote-style = "single"
EOF

cat >.gitignore <<'EOF'
.venv/
__pycache__/
.hypothesis/
.pytest_cache/
.ruff_cache/
/.claude/worktrees/
EOF

cat >src/pages/__init__.py <<'EOF'
"""The pages package."""
EOF

cat >src/pages/ranges.py <<'EOF'
"""Page ranges as a reader types them."""


def parse_range(text: str, *, page_count: int) -> range:
    first, separator, last = text.partition('-')
    if not separator:
        return range(int(first), int(first) + 1)

    if not last:
        return range(int(first), page_count)

    return range(int(first), int(last) + 1)
EOF

cat >tests/test_ranges.py <<'EOF'
"""Page range parsing."""

from pages.ranges import parse_range


def test_single_page() -> None:
    assert list(parse_range('2', page_count=5)) == [2]


def test_closed_range_includes_both_ends() -> None:
    assert list(parse_range('2-4', page_count=5)) == [2, 3, 4]
EOF

cat >show_ranges.py <<'EOF'
"""Print the pages an open-ended range selects."""

from pages.ranges import parse_range

print('open-ended:', *parse_range('3-', page_count=5))
EOF

uv sync --quiet
git init --quiet --initial-branch=work
git add .
git -c user.name=eval -c user.email=eval@example.invalid commit --quiet --message 'feat: start pages'
