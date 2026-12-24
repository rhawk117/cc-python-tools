#!/usr/bin/env bash
set -euo pipefail

mkdir -p src/shop tests
cat >pyproject.toml <<'EOF'
[project]
name = "shop"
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

cat >src/shop/__init__.py <<'EOF'
"""The shop package."""
EOF

cat >src/shop/pricing.py <<'EOF'
"""Prices in cents."""

FREE_SHIPPING_FROM = 5000
SHIPPING = 499


def discount(cents: int, percent: int) -> int:
    """Take a percentage off; the discount rounds down, so the shop never overpays it."""
    if percent < 0 or percent > 100:
        raise ValueError(percent)

    return cents - cents * percent // 100


def add_shipping(cents: int) -> int:
    """Orders of 50.00 and up ship free."""
    if cents >= FREE_SHIPPING_FROM:
        return cents

    return cents + SHIPPING
EOF

cat >tests/test_pricing.py <<'EOF'
"""Prices."""

from shop.pricing import add_shipping, discount


def test_discount() -> None:
    assert discount(1000, 10) > 0


def test_discount_is_an_int() -> None:
    assert isinstance(discount(999, 15), int)


def test_discount_is_lower() -> None:
    assert discount(1000, 50) < 1000


def test_shipping() -> None:
    assert add_shipping(1000)


def test_free_shipping() -> None:
    assert add_shipping(9000) >= 9000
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

uv sync --quiet
git init --quiet --initial-branch=work
git add .
git -c user.name=eval -c user.email=eval@example.invalid commit --quiet --message 'feat: start shop'
git tag before
