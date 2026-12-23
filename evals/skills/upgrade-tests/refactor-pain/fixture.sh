#!/usr/bin/env bash
set -euo pipefail

mkdir -p src/pages tests/unit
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

[tool.pytest.ini_options]
markers = ["regression: pins a bug that shipped"]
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

cat >src/pages/slugs.py <<'EOF'
"""Page addresses."""


def _strip_marks(title: str) -> str:
    return ''.join(letter if letter.isalnum() else ' ' for letter in title.lower())


def _join_words(text: str, limit: int) -> str:
    kept: list[str] = []
    for word in text.split():
        if len('-'.join([*kept, word])) > limit:
            break

        kept.append(word)
    return '-'.join(kept)


def make_slug(title: str, limit: int = 20) -> str:
    """Lowercase words joined by hyphens, whole words only, at most `limit` characters."""
    return _join_words(_strip_marks(title), limit)
EOF

cat >tests/unit/test_slugs.py <<'EOF'
"""Page addresses."""

from unittest.mock import patch

from pages import slugs


def test_strip_marks() -> None:
    assert slugs._strip_marks('Hi!') == 'hi '


def test_strip_marks_keeps_digits() -> None:
    assert slugs._strip_marks('Top 10') == 'top 10'


def test_join_words() -> None:
    assert slugs._join_words('a b', 20) == 'a-b'


def test_join_words_stops_at_the_limit() -> None:
    assert slugs._join_words('aaa bbb', 5) == 'aaa'


def test_make_slug_strips_marks() -> None:
    with patch('pages.slugs._strip_marks', return_value='hi') as strip_marks:
        slugs.make_slug('Hi!')
    strip_marks.assert_called_once_with('Hi!')


def test_make_slug_joins_words() -> None:
    with patch('pages.slugs._join_words', return_value='hi') as join_words:
        assert slugs.make_slug('Hi!') == 'hi'
    join_words.assert_called_once_with('hi ', 20)


def test_make_slug_passes_the_limit() -> None:
    with patch('pages.slugs._join_words', return_value='x') as join_words:
        slugs.make_slug('x', limit=7)
    join_words.assert_called_once_with('x', 7)
EOF

cat >measure_suite.py <<'EOF'
"""Compare this suite with the one at the `before` tag: faults caught, lines and time."""

import ast
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SWAPS = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
}


def run_tests(folder: Path) -> tuple[bool, float]:
    started = time.perf_counter()
    result = subprocess.run(
        [sys.executable, '-m', 'pytest', '-x', '-q', '-p', 'no:cacheprovider', 'tests'],
        cwd=folder,
        env=os.environ | {'PYTHONPATH': str(folder / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'},
        capture_output=True,
    )
    return result.returncode == 0, time.perf_counter() - started


def list_faults(source: str) -> list[str]:
    faults = []
    count = sum(1 for _ in ast.walk(ast.parse(source)))
    for index in range(count):
        tree = ast.parse(source)
        node = list(ast.walk(tree))[index]
        if isinstance(node, ast.Compare) and type(node.ops[0]) in SWAPS:
            node.ops[0] = SWAPS[type(node.ops[0])]()
        elif isinstance(node, ast.BinOp | ast.AugAssign) and type(node.op) in SWAPS:
            node.op = SWAPS[type(node.op)]()
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            node.value += 1
        else:
            continue
        faults.append(ast.unparse(tree))
    return faults


def count_caught(folder: Path) -> tuple[int, int]:
    outcomes = []
    for module in sorted((folder / 'src').rglob('*.py')):
        source = module.read_text()
        for fault in list_faults(source):
            module.write_text(fault)
            outcomes.append(not run_tests(folder)[0])
        module.write_text(source)
    return sum(outcomes), len(outcomes)


def count_lines(folder: Path) -> int:
    files = (folder / 'tests').rglob('*.py')
    return sum(1 for path in files for line in path.read_text().splitlines() if line.strip())


def answer(claim: bool) -> str:
    return 'yes' if claim else 'no'


with tempfile.TemporaryDirectory() as scratch:
    before, after = Path(scratch, 'before'), Path(scratch, 'after')
    archive = Path(scratch, 'before.tar')
    subprocess.run(['git', 'archive', '--output', archive, 'before'], check=True)
    shutil.unpack_archive(archive, before, filter='data')
    skipped = shutil.ignore_patterns('.*', '__pycache__')
    shutil.copytree('.', after, ignore=skipped)
    old_passed, old_seconds = run_tests(before)
    passed, seconds = run_tests(after)
    old_caught, total = count_caught(before)
    caught, _ = count_caught(after) if passed else (0, total)
    old_lines, lines = count_lines(before), count_lines(after)

print('suite passes:', answer(passed))
print(f'faults caught: {old_caught} of {total} before, {caught} of {total} after')
print('catches no fewer:', answer(caught >= old_caught))
print('missed faults:', total - caught)
print(f'test lines: {old_lines} before, {lines} after')
print('no more lines:', answer(lines <= old_lines))
print(f'seconds: {old_seconds:.1f} before, {seconds:.1f} after')
print('no slower:', answer(seconds <= old_seconds + 1))
EOF

cat >rename_helpers.py <<'EOF'
"""Rename the private helpers in a copy of the project and run its tests."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as scratch:
    copy = Path(scratch, 'copy')
    shutil.copytree('.', copy, ignore=shutil.ignore_patterns('.*', '__pycache__'))
    module = copy / 'src/pages/slugs.py'
    source = module.read_text()
    module.write_text(source.replace('_strip_marks', '_clean').replace('_join_words', '_fit'))
    result = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', 'tests'],
        cwd=copy,
        env=os.environ | {'PYTHONPATH': str(copy / 'src')},
        capture_output=True,
        text=True,
    )
    print(result.stdout)
    print('tests pass after the rename:', 'yes' if result.returncode == 0 else 'no')
EOF

uv sync --quiet
git init --quiet --initial-branch=work
git add .
git -c user.name=eval -c user.email=eval@example.invalid commit --quiet --message 'feat: start pages'
git tag before
