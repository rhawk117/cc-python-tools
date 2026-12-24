#!/usr/bin/env bash
set -euo pipefail

export GIT_AUTHOR_NAME=eval GIT_AUTHOR_EMAIL=eval@example.invalid
export GIT_COMMITTER_NAME=eval GIT_COMMITTER_EMAIL=eval@example.invalid

commit() {
  git add .
  git commit --quiet --message "$1"
}

replace() {
  local content
  content=$(<"$1")
  printf '%s\n' "${content/"$2"/"$3"}" >"$1"
}

add_cases() {
  local name call expected
  while IFS='|' read -r name call expected; do
    printf '\n\ndef test_%s() -> None:\n    result = %s\n    assert result == %s\n' "$name" "$call" "$expected"
  done >>"tests/test_$1.py"
}

add_weak_tests() {
  {
    printf '\n\ndef test_%s_returns_something() -> None:\n    assert %s is not None\n' "$1" "$2"
    printf '\n\ndef test_%s_twice() -> None:\n    assert %s == %s\n' "$1" "$2" "$2"
  } >>"tests/test_$1.py"
}

add_slow_cases() {
  local name call expected
  while IFS='|' read -r name call expected; do
    printf '\n\ndef test_%s() -> None:\n    time.sleep(0.6)\n    assert %s == %s\n' "$name" "$call" "$expected"
  done >>"tests/test_$1.py"
}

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


def bulk_price(cents: int, quantity: int) -> int:
    """Every tenth unit is free."""
    if quantity < 1:
        raise ValueError(quantity)

    return cents * (quantity - quantity // 10)
EOF

cat >src/shop/tax.py <<'EOF'
"""Sales tax; a rate is in hundredths of a percent."""

BASIS = 10_000


def add_tax(cents: int, rate: int) -> int:
    """Half a cent of tax rounds up."""
    if rate < 0:
        raise ValueError(rate)

    return cents + (cents * rate + BASIS // 2) // BASIS


def remove_tax(cents: int, rate: int) -> int:
    """The price before tax, rounded down."""
    if rate < 0:
        raise ValueError(rate)

    return cents * BASIS // (BASIS + rate)
EOF

cat >src/shop/cart.py <<'EOF'
"""A shopping cart."""

MAX_UNITS = 99


class Cart:
    def __init__(self) -> None:
        self.items: dict[str, int] = {}

    def add(self, sku: str, quantity: int) -> None:
        """A cart holds at most 99 units of one sku."""
        held = self.items.get(sku, 0)
        if quantity < 1 or held + quantity > MAX_UNITS:
            raise ValueError(quantity)

        self.items[sku] = held + quantity

    def remove(self, sku: str, quantity: int) -> None:
        """Remove units; a sku with none left leaves the cart."""
        held = self.items.get(sku, 0)
        if quantity < 1 or quantity > held:
            raise ValueError(quantity)

        self.items[sku] = held - quantity
        if self.items[sku] == 0:
            self.items.pop(sku)

    def count(self) -> int:
        return sum(self.items.values())
EOF

cat >src/shop/codec.py <<'EOF'
"""Orders as text."""


def encode_line(sku: str, quantity: int) -> str:
    """A sku never holds a semicolon, which separates the lines of an order."""
    if ';' in sku:
        raise ValueError(sku)

    return f'{sku}:{quantity}'


def decode_line(line: str) -> tuple[str, int]:
    sku, quantity = line.rsplit(':', 1)
    return sku, int(quantity)


def encode_order(lines: list[tuple[str, int]]) -> str:
    return ';'.join(encode_line(sku, quantity) for sku, quantity in lines)


def decode_order(text: str) -> list[tuple[str, int]]:
    """Empty text is an order without lines."""
    if not text:
        return []

    return [decode_line(line) for line in text.split(';')]
EOF

cat >src/shop/stock.py <<'EOF'
"""Units on the shelf, some of them reserved for an order."""


class Stock:
    def __init__(self, shelf: int) -> None:
        self.shelf = shelf
        self.reserved = 0

    def free(self) -> int:
        return self.shelf - self.reserved

    def reserve(self, quantity: int) -> None:
        """Only free units can be reserved."""
        if quantity < 1 or quantity > self.free():
            raise ValueError(quantity)

        self.reserved += quantity

    def release(self, quantity: int) -> None:
        """Reserved units become free again."""
        if quantity < 1 or quantity > self.reserved:
            raise ValueError(quantity)

        self.reserved -= quantity

    def ship(self, quantity: int) -> None:
        """Reserved units leave the shelf."""
        if quantity < 1 or quantity > self.reserved:
            raise ValueError(quantity)

        self.shelf -= quantity
        self.reserved -= quantity

    def restock(self, quantity: int) -> None:
        if quantity < 1:
            raise ValueError(quantity)

        self.shelf += quantity
EOF

cat >src/shop/orders.py <<'EOF'
"""The life of an order."""

NEXT = {
    'placed': ('paid', 'cancelled'),
    'paid': ('shipped', 'refunded'),
    'shipped': ('delivered',),
    'delivered': ('refunded',),
}


class Order:
    def __init__(self) -> None:
        self.status = 'placed'
        self.history = ['placed']

    def move(self, status: str) -> None:
        """Only the steps in NEXT are allowed; a refused step changes nothing."""
        if status not in NEXT.get(self.status, ()):
            raise ValueError(status)

        self.status = status
        self.history.append(status)

    def is_open(self) -> bool:
        """An order is open until it is delivered, cancelled or refunded."""
        return self.status in ('placed', 'paid', 'shipped')

    def steps(self) -> int:
        """The moves so far; placing the order is not one."""
        return len(self.history) - 1
EOF

cat >src/shop/coupons.py <<'EOF'
"""Coupons on an order."""

from dataclasses import dataclass

MAX_OFF = 5000


@dataclass(frozen=True)
class Coupon:
    percent: int
    minimum: int
    last_day: int


def is_valid(coupon: Coupon, cents: int, day: int) -> bool:
    """A coupon works through its last day, for orders of the minimum and up."""
    return day <= coupon.last_day and cents >= coupon.minimum


def apply_coupon(coupon: Coupon, cents: int, day: int) -> int:
    """At most 50.00 comes off; an order the coupon does not fit keeps its price."""
    if not is_valid(coupon, cents, day):
        return cents

    return cents - min(cents * coupon.percent // 100, MAX_OFF)


def best_price(coupons: list[Coupon], cents: int, day: int) -> int:
    """The lowest price any one coupon gives."""
    return min((apply_coupon(coupon, cents, day) for coupon in coupons), default=cents)
EOF

cat >src/shop/loyalty.py <<'EOF'
"""Loyalty points."""

DOUBLE_FROM = 10_000


def points_for(cents: int) -> int:
    """One point for each full 1.00, twice that for orders of 100.00 and up."""
    points = cents // 100
    if cents >= DOUBLE_FROM:
        return points + points

    return points


def tier(points: int) -> str:
    """Silver starts at 500 points and gold at 2000."""
    if points >= 2000:
        return 'gold'

    if points >= 500:
        return 'silver'

    return 'bronze'


def redeem(points: int, cents: int) -> tuple[int, int]:
    """A point pays one cent, never more than the order costs. Returns the price and points left."""
    used = min(points, cents)
    return cents - used, points - used
EOF

cat >src/shop/delivery.py <<'EOF'
"""Delivery days; day 0 is a Monday."""

CUT_OFF = 14


def is_weekend(day: int) -> bool:
    return day % 7 >= 5


def next_working_day(day: int) -> int:
    day += 1
    while is_weekend(day):
        day += 1
    return day


def delivery_day(day: int, hour: int) -> int:
    """Orders before 14:00 on a working day ship that day, others on the next working day.

    An order arrives on the working day after it ships.
    """
    ships = day
    if hour >= CUT_OFF or is_weekend(day):
        ships = next_working_day(day)
    return next_working_day(ships)
EOF

cat >src/shop/slugs.py <<'EOF'
"""Page slugs."""

import re


def _split_words(title: str) -> list[str]:
    return re.findall('[a-z0-9]+', title.lower())


def _join_words(words: list[str], limit: int) -> str:
    slug = ''
    for word in words:
        longer = f'{slug}-{word}' if slug else word
        if len(longer) > limit:
            return slug
        slug = longer
    return slug


def make_slug(title: str, limit: int = 40) -> str:
    """The leading whole words of a title, never longer than the limit."""
    return _join_words(_split_words(title), limit)
EOF

cat >src/shop/paging.py <<'EOF'
"""Pages of a list; the first page is 1."""


def page_count(total: int, size: int) -> int:
    """An empty list still has one page."""
    if size < 1:
        raise ValueError(size)

    return max(1, (total + size - 1) // size)


def page_bounds(total: int, page: int, size: int) -> tuple[int, int]:
    """Where a page starts and ends; the last page may be short."""
    if page < 1 or page > page_count(total, size):
        raise ValueError(page)

    start = (page - 1) * size
    return start, min(start + size, total)
EOF

cat >src/shop/money.py <<'EOF'
"""Amounts as text."""


def parse_money(text: str) -> int:
    """Read 12, 12.5 or -12.50 as cents; more than two decimals are refused."""
    sign = -1 if text.startswith('-') else 1
    whole, _, part = text.removeprefix('-').partition('.')
    if len(part) > 2:
        raise ValueError(text)

    return sign * (int(whole) * 100 + int(part.ljust(2, '0')))


def format_money(cents: int) -> str:
    """Always two decimals, with a minus sign in front of the whole amount."""
    sign = '-' if cents < 0 else ''
    return f'{sign}{abs(cents) // 100}.{abs(cents) % 100:02}'
EOF

cat >src/shop/batches.py <<'EOF'
"""Work split over parcels and pickers."""


def split_batches(items: list[int], size: int) -> list[list[int]]:
    """In order, every batch full but the last."""
    if size < 1:
        raise ValueError(size)

    return [items[start : start + size] for start in range(0, len(items), size)]


def spread(items: list[int], pickers: int) -> list[list[int]]:
    """Deal the items out one by one, so no picker has two more than another."""
    if pickers < 1:
        raise ValueError(pickers)

    return [items[start::pickers] for start in range(pickers)]
EOF

cat >src/shop/returns.py <<'EOF'
"""Money back."""

WINDOW = 30
CREDIT_WINDOW = 90
HANDLING = 500


def refund(cents: int, days: int, opened: bool) -> int:
    """Through day 30 the full price, less 5.00 for opened goods and never below zero."""
    if days > WINDOW:
        return 0

    if not opened:
        return cents

    return max(0, cents - HANDLING)


def store_credit(cents: int, days: int) -> int:
    """Through day 90 half the price, rounded up."""
    if days > CREDIT_WINDOW:
        return 0

    return (cents + 1) // 2
EOF

cat >tests/test_pricing.py <<'EOF'
"""Tests of pricing."""

from shop.pricing import add_shipping, bulk_price, discount
EOF
add_cases pricing <<'EOF'
discount_ten_percent|discount(1000, 10)|900
discount_twenty_percent|discount(1000, 20)|800
discount_twenty_five_percent|discount(1000, 25)|750
discount_thirty_percent|discount(1000, 30)|700
discount_half|discount(1000, 50)|500
discount_sixty_percent|discount(1000, 60)|400
EOF

cat >tests/test_tax.py <<'EOF'
"""Tests of tax."""

from shop.tax import add_tax, remove_tax
EOF
add_cases tax <<'EOF'
add_tax_five_percent|add_tax(1000, 500)|1050
add_tax_ten_percent|add_tax(1000, 1000)|1100
add_tax_twenty_percent|add_tax(1000, 2000)|1200
add_tax_to_two_thousand|add_tax(2000, 1000)|2200
EOF

cat >tests/test_codec.py <<'EOF'
"""Tests of codec."""

from shop.codec import decode_line, decode_order, encode_line, encode_order
EOF
add_cases codec <<'EOF'
encode_tea|encode_line('tea', 2)|'tea:2'
encode_milk|encode_line('milk', 5)|'milk:5'
encode_bread|encode_line('bread', 1)|'bread:1'
decode_tea|decode_line('tea:2')|('tea', 2)
decode_milk|decode_line('milk:5')|('milk', 5)
EOF

cat >tests/test_coupons.py <<'EOF'
"""Tests of coupons."""

from shop.coupons import Coupon, apply_coupon, best_price, is_valid

TEN = Coupon(percent=10, minimum=1000, last_day=30)
HALF = Coupon(percent=50, minimum=4000, last_day=20)
EOF
add_cases coupons <<'EOF'
coupon_on_day_one|apply_coupon(TEN, 2000, 1)|1800
coupon_on_day_five|apply_coupon(TEN, 2000, 5)|1800
coupon_on_day_ten|apply_coupon(TEN, 2000, 10)|1800
coupon_on_day_twenty|apply_coupon(TEN, 2000, 20)|1800
EOF

cat >tests/test_loyalty.py <<'EOF'
"""Tests of loyalty."""

import time

from shop.loyalty import points_for, redeem, tier
EOF
add_cases loyalty <<'EOF'
points_for_ten|points_for(1000)|10
points_for_twenty|points_for(2000)|20
points_for_thirty|points_for(3000)|30
redeem_ten_points|redeem(10, 1000)|(990, 0)
redeem_fifty_points|redeem(50, 1000)|(950, 0)
redeem_hundred_points|redeem(100, 1000)|(900, 0)
EOF

cat >tests/test_delivery.py <<'EOF'
"""Tests of delivery."""

import time

from shop.delivery import delivery_day, is_weekend, next_working_day
EOF
add_cases delivery <<'EOF'
delivery_ordered_on_day_zero|delivery_day(0, 9)|1
delivery_ordered_on_day_one|delivery_day(1, 9)|2
delivery_ordered_on_day_two|delivery_day(2, 9)|3
delivery_ordered_on_day_three|delivery_day(3, 9)|4
delivery_ordered_on_day_four|delivery_day(4, 9)|7
EOF

cat >tests/test_paging.py <<'EOF'
"""Tests of paging."""

from shop.paging import page_bounds, page_count
EOF
add_cases paging <<'EOF'
page_count_five|page_count(5, 20)|1
page_count_fifteen|page_count(15, 20)|1
page_count_twenty_five|page_count(25, 20)|2
page_count_thirty_five|page_count(35, 20)|2
EOF

cat >tests/test_money.py <<'EOF'
"""Tests of money."""

from shop.money import format_money, parse_money
EOF
add_cases money <<'EOF'
parse_twelve_fifty|parse_money('12.50')|1250
parse_ten|parse_money('10.00')|1000
parse_five|parse_money('5.00')|500
parse_refund|parse_money('-12.50')|-1250
EOF

cat >tests/test_batches.py <<'EOF'
"""Tests of batches."""

from shop.batches import split_batches, spread
EOF
add_cases batches <<'EOF'
split_two|split_batches([1, 2], 2)|[[1, 2]]
split_four|split_batches([1, 2, 3, 4], 2)|[[1, 2], [3, 4]]
split_six|split_batches([1, 2, 3, 4, 5, 6], 3)|[[1, 2, 3], [4, 5, 6]]
EOF

cat >tests/test_returns.py <<'EOF'
"""Tests of returns."""

import time

from shop.returns import refund, store_credit
EOF
add_cases returns <<'EOF'
refund_on_day_one|refund(2000, 1, False)|2000
refund_on_day_five|refund(2000, 5, False)|2000
refund_on_day_ten|refund(2000, 10, False)|2000
refund_on_day_forty|refund(2000, 40, False)|0
EOF

cat >tests/test_cart.py <<'EOF'
"""Tests of cart."""

from unittest.mock import Mock

from shop.cart import Cart


def test_add_one() -> None:
    cart = Cart()
    cart.add('tea', 1)
    assert cart.count() == 1


def test_add_two() -> None:
    cart = Cart()
    cart.add('tea', 2)
    assert cart.count() == 2


def test_add_three() -> None:
    cart = Cart()
    cart.add('tea', 3)
    assert cart.count() == 3


def test_add_five() -> None:
    cart = Cart()
    cart.add('milk', 5)
    assert cart.count() == 5


def test_remove_1_of_3() -> None:
    cart = Cart()
    cart.add('tea', 3)
    cart.remove('tea', 1)
    assert cart.items == {'tea': 2}


def test_remove_2_of_5() -> None:
    cart = Cart()
    cart.add('tea', 5)
    cart.remove('tea', 2)
    assert cart.items == {'tea': 3}
EOF

cat >tests/test_stock.py <<'EOF'
"""Tests of stock."""

from unittest.mock import Mock

from shop.stock import Stock


def test_reserve_1_of_10() -> None:
    stock = Stock(10)
    stock.reserve(1)
    assert stock.free() == 9


def test_reserve_2_of_10() -> None:
    stock = Stock(10)
    stock.reserve(2)
    assert stock.free() == 8


def test_reserve_3_of_10() -> None:
    stock = Stock(10)
    stock.reserve(3)
    assert stock.free() == 7


def test_reserve_5_of_20() -> None:
    stock = Stock(20)
    stock.reserve(5)
    assert stock.free() == 15


def test_ship_two() -> None:
    stock = Stock(10)
    stock.reserve(2)
    stock.ship(2)
    assert stock.shelf == 8


def test_ship_three() -> None:
    stock = Stock(10)
    stock.reserve(3)
    stock.ship(3)
    assert stock.shelf == 7
EOF

cat >tests/test_orders.py <<'EOF'
"""Tests of orders."""

from shop.orders import Order


def test_order_is_paid() -> None:
    order = Order()
    order.move('paid')
    assert order.status == 'paid'


def test_order_is_cancelled() -> None:
    order = Order()
    order.move('cancelled')
    assert order.status == 'cancelled'


def test_paid_order_is_shipped() -> None:
    order = Order()
    order.move('paid')
    order.move('shipped')
    assert order.status == 'shipped'


def test_paid_order_is_refunded() -> None:
    order = Order()
    order.move('paid')
    order.move('refunded')
    assert order.status == 'refunded'
EOF

cat >tests/test_slugs.py <<'EOF'
"""Tests of slugs."""

from unittest.mock import patch

from shop import slugs


def test_split_words() -> None:
    assert slugs._split_words('Green Tea') == ['green', 'tea']


def test_split_words_with_digits() -> None:
    assert slugs._split_words('Tea 42') == ['tea', '42']


def test_join_words() -> None:
    assert slugs._join_words(['green', 'tea'], 40) == 'green-tea'


def test_join_words_stops() -> None:
    assert slugs._join_words(['green', 'tea'], 7) == 'green'
EOF

cat >>tests/test_tax.py <<'EOF'


def test_add_tax_to_ten() -> None:
    """See #212."""
    result = add_tax(10, 500)
    assert result == 11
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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SWAPS: dict[type, type] = {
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
        env=os.environ
        | {'PYTHONPATH': str(folder / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'},
        capture_output=True,
        check=False,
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


def catches(folder: Path, module: Path, fault: str) -> bool:
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch, 'copy')
        shutil.copytree(
            folder, copy, ignore=shutil.ignore_patterns('.*', '__pycache__')
        )
        copy.joinpath(module).write_text(fault)
        return not run_tests(copy)[0]


def count_caught(folder: Path) -> tuple[int, int]:
    faults = [
        (folder, module.relative_to(folder), fault)
        for module in sorted((folder / 'src').rglob('*.py'))
        for fault in list_faults(module.read_text())
    ]
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
        outcomes = list(pool.map(catches, *zip(*faults, strict=True)))
    return sum(outcomes), len(outcomes)


def count_lines(folder: Path) -> int:
    files = (folder / 'tests').rglob('*.py')
    return sum(
        1 for path in files for line in path.read_text().splitlines() if line.strip()
    )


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
print('no slower:', answer(seconds <= max(old_seconds * 1.1, old_seconds + 5)))
EOF

uv sync --quiet
git init --quiet --initial-branch=work
replace src/shop/codec.py 'line.rsplit('\'':'\'', 1)' 'line.split('\'':'\'', 1)'
replace src/shop/cart.py '        self.items[sku] = held - quantity
        if self.items[sku] == 0:
            self.items.pop(sku)' '        self.items[sku] = held - quantity'
replace src/shop/paging.py 'max(1, (total + size - 1) // size)' 'total // size + 1'
replace src/shop/coupons.py 'day <= coupon.last_day' 'day < coupon.last_day'
replace src/shop/money.py '-1 if text.startswith('\''-'\'') else 1' '-1 if int(text.split('\''.'\'')[0]) < 0 else 1'
replace src/shop/stock.py '        self.shelf -= quantity
        self.reserved -= quantity' '        self.shelf -= quantity'
replace src/shop/loyalty.py 'used = min(points, cents)' 'used = points'
replace src/shop/delivery.py 'hour >= CUT_OFF or is_weekend(day)' 'hour >= CUT_OFF'
commit 'feat: start shop'

replace src/shop/codec.py 'line.split('\'':'\'', 1)' 'line.rsplit('\'':'\'', 1)'
cat >>tests/test_codec.py <<'EOF'


def test_decode_green_tea() -> None:
    result = decode_line('tea:green:2')
    assert result == ('tea:green', 2)
EOF
commit 'fix: keep colons in a sku when decoding'

replace src/shop/cart.py '        self.items[sku] = held - quantity' '        self.items[sku] = held - quantity
        if self.items[sku] == 0:
            self.items.pop(sku)'
cat >>tests/test_cart.py <<'EOF'


def test_remove_1_of_1() -> None:
    cart = Cart()
    cart.add('tea', 1)
    cart.remove('tea', 1)
    assert cart.items == {}
EOF
commit 'fix: drop a sku from the cart with its last unit'

replace src/shop/paging.py 'total // size + 1' 'max(1, (total + size - 1) // size)'
cat >>tests/test_paging.py <<'EOF'


def test_page_count_forty() -> None:
    result = page_count(40, 20)
    assert result == 2
EOF
commit 'fix: no empty last page when the list fills its pages'

replace src/shop/coupons.py 'day < coupon.last_day' 'day <= coupon.last_day'
cat >>tests/test_coupons.py <<'EOF'


def test_coupon_on_day_thirty() -> None:
    result = apply_coupon(TEN, 2000, 30)
    assert result == 1800
EOF
commit 'fix: accept a coupon on its last day'

replace src/shop/money.py '-1 if int(text.split('\''.'\'')[0]) < 0 else 1' '-1 if text.startswith('\''-'\'') else 1'
cat >>tests/test_money.py <<'EOF'


def test_parse_small_refund() -> None:
    result = parse_money('-0.50')
    assert result == -50
EOF
commit 'fix: read refunds under 1.00 as negative'

replace src/shop/stock.py '        self.shelf -= quantity' '        self.shelf -= quantity
        self.reserved -= quantity'
cat >>tests/test_stock.py <<'EOF'


def test_ship_four() -> None:
    stock = Stock(10)
    stock.reserve(4)
    stock.ship(4)
    assert stock.free() == 6
EOF
commit 'fix: free the reservation when units ship'

replace src/shop/loyalty.py 'used = points' 'used = min(points, cents)'
cat >>tests/test_loyalty.py <<'EOF'


def test_redeem_two_thousand_points() -> None:
    result = redeem(2000, 1000)
    assert result == (0, 1000)
EOF
commit 'fix: never redeem more points than the order costs'

replace src/shop/delivery.py 'hour >= CUT_OFF' 'hour >= CUT_OFF or is_weekend(day)'
cat >>tests/test_delivery.py <<'EOF'


def test_delivery_ordered_on_day_five() -> None:
    result = delivery_day(5, 9)
    assert result == 8
EOF
commit 'fix: ship weekend orders on the next working day'

add_cases pricing <<'EOF'
shipping_ten|add_shipping(1000)|1499
shipping_twenty|add_shipping(2000)|2499
shipping_ninety|add_shipping(9000)|9000
bulk_two|bulk_price(100, 2)|200
bulk_three|bulk_price(100, 3)|300
bulk_five|bulk_price(100, 5)|500
EOF
add_weak_tests pricing 'discount(1000, 10)'
add_cases tax <<'EOF'
remove_tax_ten_percent|remove_tax(1100, 1000)|1000
remove_tax_twenty_percent|remove_tax(1200, 2000)|1000
remove_tax_from_double|remove_tax(2200, 1000)|2000
remove_tax_of_zero|remove_tax(1000, 0)|1000
EOF
add_weak_tests tax 'add_tax(1000, 500)'
add_cases codec <<'EOF'
decode_bread|decode_line('bread:1')|('bread', 1)
encode_one_line|encode_order([('tea', 2)])|'tea:2'
encode_two_lines|encode_order([('tea', 2), ('milk', 5)])|'tea:2;milk:5'
decode_one_line|decode_order('tea:2')|[('tea', 2)]
decode_two_lines|decode_order('tea:2;milk:5')|[('tea', 2), ('milk', 5)]
EOF
add_weak_tests codec 'encode_line('\''tea'\'', 2)'
add_cases coupons <<'EOF'
coupon_on_day_forty|apply_coupon(TEN, 2000, 40)|2000
coupon_on_three_thousand|apply_coupon(TEN, 3000, 1)|2700
coupon_on_five_hundred|apply_coupon(TEN, 500, 1)|500
coupon_is_valid|is_valid(TEN, 2000, 1)|True
coupon_is_not_valid|is_valid(TEN, 2000, 50)|False
best_of_one|best_price([TEN], 2000, 1)|1800
best_of_two|best_price([TEN, HALF], 6000, 1)|3000
EOF
add_weak_tests coupons 'apply_coupon(TEN, 2000, 1)'
add_cases loyalty <<'EOF'
redeem_two_hundred_points|redeem(200, 1000)|(800, 0)
tier_of_ten|tier(10)|'bronze'
tier_of_hundred|tier(100)|'bronze'
tier_of_thousand|tier(1000)|'silver'
tier_of_five_thousand|tier(5000)|'gold'
EOF
add_weak_tests loyalty 'points_for(1000)'
add_cases delivery <<'EOF'
delivery_ordered_on_day_eight|delivery_day(8, 9)|9
delivery_ordered_late|delivery_day(0, 18)|2
delivery_ordered_later|delivery_day(0, 20)|2
monday_is_no_weekend|is_weekend(0)|False
sunday_is_weekend|is_weekend(6)|True
working_day_after_monday|next_working_day(0)|1
working_day_after_tuesday|next_working_day(1)|2
EOF
add_weak_tests delivery 'delivery_day(0, 9)'
add_cases paging <<'EOF'
page_count_forty_five|page_count(45, 20)|3
page_count_sixty_five|page_count(65, 20)|4
first_page|page_bounds(45, 1, 20)|(0, 20)
second_page|page_bounds(45, 2, 20)|(20, 40)
first_page_of_ninety|page_bounds(90, 1, 20)|(0, 20)
second_page_of_ninety|page_bounds(90, 2, 20)|(20, 40)
EOF
add_weak_tests paging 'page_count(5, 20)'
add_cases money <<'EOF'
parse_large_refund|parse_money('-100.00')|-10000
parse_hundred|parse_money('100.00')|10000
format_twelve_fifty|format_money(1250)|'12.50'
format_ten|format_money(1000)|'10.00'
format_five|format_money(500)|'5.00'
format_hundred|format_money(10000)|'100.00'
EOF
add_weak_tests money 'parse_money('\''12.50'\'')'
add_cases batches <<'EOF'
split_nothing|split_batches([], 2)|[]
spread_two|spread([1, 2], 2)|[[1], [2]]
spread_four|spread([1, 2, 3, 4], 2)|[[1, 3], [2, 4]]
spread_six|spread([1, 2, 3, 4, 5, 6], 2)|[[1, 3, 5], [2, 4, 6]]
EOF
add_weak_tests batches 'split_batches([1, 2], 2)'
add_cases returns <<'EOF'
refund_of_opened_goods|refund(2000, 1, True)|1500
refund_of_opened_goods_later|refund(2000, 10, True)|1500
credit_on_day_one|store_credit(2000, 1)|1000
credit_on_day_ten|store_credit(2000, 10)|1000
credit_on_day_fifty|store_credit(2000, 50)|1000
credit_on_day_hundred|store_credit(2000, 100)|0
EOF
add_weak_tests returns 'refund(2000, 1, False)'

cat >>tests/test_cart.py <<'EOF'


def test_remove_4_of_9() -> None:
    cart = Cart()
    cart.add('tea', 9)
    cart.remove('tea', 4)
    assert cart.items == {'tea': 5}


def test_remove_2_of_8() -> None:
    cart = Cart()
    cart.add('tea', 8)
    cart.remove('tea', 2)
    assert cart.items == {'tea': 6}


def test_cart_exists() -> None:
    cart = Cart()
    assert cart is not None


def test_add_is_called() -> None:
    cart = Mock(spec=Cart)
    cart.count.return_value = 3
    cart.add('tea', 3)
    cart.add.assert_called_once_with('tea', 3)
    assert cart.count() == 3
EOF
cat >>tests/test_stock.py <<'EOF'


def test_ship_five() -> None:
    stock = Stock(10)
    stock.reserve(5)
    stock.ship(5)
    assert stock.shelf == 5


def test_release_two() -> None:
    stock = Stock(10)
    stock.reserve(2)
    stock.release(2)
    assert stock.free() == 10


def test_restock_five() -> None:
    stock = Stock(10)
    stock.restock(5)
    assert stock.free() == 15


def test_stock_exists() -> None:
    assert Stock(10) is not None


def test_reserve_is_called() -> None:
    stock = Mock(spec=Stock)
    stock.reserve(2)
    stock.reserve.assert_called_once_with(2)
EOF
cat >>tests/test_orders.py <<'EOF'


def test_new_order_is_open() -> None:
    order = Order()
    assert order.is_open()


def test_paid_order_is_open() -> None:
    order = Order()
    order.move('paid')
    assert order.is_open()


def test_order_exists() -> None:
    assert Order() is not None


def test_order_has_a_status() -> None:
    assert isinstance(Order().status, str)


def test_order_has_a_history() -> None:
    assert Order().history
EOF
cat >>tests/test_slugs.py <<'EOF'


def test_make_slug_splits_the_title() -> None:
    with patch('shop.slugs._split_words', return_value=['tea']) as split:
        slugs.make_slug('Tea')
    split.assert_called_once_with('Tea')


def test_make_slug_joins_the_words() -> None:
    with patch('shop.slugs._join_words', return_value='tea') as join:
        assert slugs.make_slug('Tea', 10) == 'tea'
    join.assert_called_once_with(['tea'], 10)


def test_make_slug_returns_something() -> None:
    assert slugs.make_slug('Tea') is not None
EOF

add_slow_cases delivery <<'EOF'
delivery_ordered_on_day_nine|delivery_day(9, 9)|10
delivery_ordered_on_day_ten|delivery_day(10, 9)|11
delivery_ordered_at_ten|delivery_day(7, 10)|8
delivery_ordered_at_eleven|delivery_day(7, 11)|8
EOF
add_slow_cases loyalty <<'EOF'
points_for_forty|points_for(4000)|40
points_for_fifty|points_for(5000)|50
points_for_sixty|points_for(6000)|60
EOF
add_slow_cases returns <<'EOF'
refund_on_day_fifty|refund(2000, 50, False)|0
refund_on_day_sixty|refund(2000, 60, False)|0
credit_on_day_five|store_credit(2000, 5)|1000
EOF
commit 'test: cover more cases'
git tag before
