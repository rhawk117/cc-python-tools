"""Locations, contexts, import aliases and name selection for symbol references."""

import ast
from collections import Counter
from dataclasses import dataclass, replace
from itertools import pairwise
from string import ascii_lowercase
from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.project_root import ProjectRoot
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_facts_mcp.calls.domain import ModuleScope, Reference, ReferenceContext
from python_facts_mcp.calls.references import find_symbol_usages
from python_facts_mcp.calls.symbols import select_targets
from python_facts_mcp.imports import ModuleRef, collect_bindings, load_project_index
from python_facts_mcp.parsing.sources import ParsedModule, SourceFile

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from python_facts_mcp.calls.domain import TargetedProject

SHOP = MappingProxyType({
    'pyproject.toml': '',
    'src/shop/__init__.py': '',
    'src/shop/models.py': """\
class Order:
    def __init__(self, total: int) -> None:
        self.total = total

    def scaled(self, factor: int) -> int:
        return self.total * factor


class Receipt:
    pass


TAX_RATE = 2


def _round(value: int) -> int:
    return value


__all__ = ['Order']
def place(total: int) -> Order:
    def build() -> Order:
        return Order(total * TAX_RATE)

    return build()
""",
    'src/shop/billing.py': """\
from shop.models import Order as PlacedOrder, Receipt


def bill(order: PlacedOrder) -> list[Receipt]:
    return order
""",
    'src/shop/api.py': """\
import shop.models
import shop.models as catalog


def submit() -> int:
    order = shop.models.place(shop.models.TAX_RATE)
    return catalog.Order(order.total).total
""",
    'tests/test_models.py': """\
from shop.models import place


def test_place() -> None:
    assert place(1).total == 1
""",
})
SHOP_TARGETS = ('src/shop/__init__.py', 'src/shop/billing.py', 'src/shop/models.py')
SHARED = MappingProxyType({
    'pkg/__init__.py': '',
    'pkg/disk.py': 'def load() -> None: ...\n',
    'pkg/network.py': 'def load() -> None: ...\n',
    'pkg/app.py': 'from pkg.disk import load\n',
})
BROKEN = MappingProxyType({
    'pyproject.toml': '',
    'src/shop/__init__.py': '',
    'src/shop/orders.py': 'def place() -> None: ...\n',
    'src/shop/broken.py': 'def broken(:\n',
    '.gitignore': 'build/\n',
    'build/generated.py': 'VALUE = 1\n',
})


@dataclass(slots=True, kw_only=True, frozen=True)
class UsageCase:
    name: str
    references: tuple[Reference, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class SelectionCase:
    requested: str
    selected: tuple[str, ...]


def replace_app(project: TargetedProject, text: str) -> TargetedProject:
    ref = ModuleRef(name='pkg.app', path='pkg/app.py', is_test=False)
    module = ParsedModule(SourceFile(ref.path, text), ast.parse(text))
    bindings = tuple(collect_bindings(ref, module.tree))
    scope = ModuleScope(name=ref.name, module=module, bindings=bindings, symbols=())
    return replace(project, scopes={**project.scopes, ref.name: scope})


def find_app_uses(project: TargetedProject) -> Counter[Reference]:
    [usage] = find_symbol_usages(project, 'pkg.disk.load')
    found = (item for item in usage.references if item.path == 'pkg/app.py')
    return Counter(item for item in found if item.context is not ReferenceContext.IMPORT)


def at(path: str, line: int, context: ReferenceContext) -> Reference:
    return Reference(path=path, line=line, context=context)


def build_project(
    root: Path, files: Mapping[str, str], target_paths: tuple[str, ...]
) -> TargetedProject:
    builder = ProjectBuilder(root=root)
    for relative, text in files.items():
        builder.write(relative, text)

    index = load_project_index(ProjectRoot(path=root))
    return select_targets(index, frozenset(target_paths))


@pytest.fixture(scope='module')
def shop(tmp_path_factory: pytest.TempPathFactory) -> TargetedProject:
    return build_project(tmp_path_factory.mktemp('shop'), SHOP, SHOP_TARGETS)


@pytest.fixture(scope='module')
def shared(tmp_path_factory: pytest.TempPathFactory) -> TargetedProject:
    targets = ('pkg/disk.py', 'pkg/network.py')
    return build_project(tmp_path_factory.mktemp('shared'), SHARED, targets)


@pytest.fixture(scope='module')
def broken(tmp_path_factory: pytest.TempPathFactory) -> TargetedProject:
    targets = ('src/shop/__init__.py', 'src/shop/orders.py', 'src/shop/broken.py')
    return build_project(tmp_path_factory.mktemp('broken'), BROKEN, targets)


class TestSymbolReferences:
    cases = st.sampled_from((
        UsageCase(
            name='Order',
            references=(
                at('src/shop/api.py', 7, ReferenceContext.CALL),
                at('src/shop/billing.py', 1, ReferenceContext.IMPORT),
                at('src/shop/billing.py', 4, ReferenceContext.ANNOTATION),
                at('src/shop/models.py', 21, ReferenceContext.ANNOTATION),
                at('src/shop/models.py', 22, ReferenceContext.ANNOTATION),
                at('src/shop/models.py', 23, ReferenceContext.CALL),
            ),
        ),
        UsageCase(
            name='shop.models.Receipt',
            references=(
                at('src/shop/billing.py', 1, ReferenceContext.IMPORT),
                at('src/shop/billing.py', 4, ReferenceContext.ANNOTATION),
            ),
        ),
        UsageCase(
            name='TAX_RATE',
            references=(
                at('src/shop/api.py', 6, ReferenceContext.NAME),
                at('src/shop/models.py', 23, ReferenceContext.NAME),
            ),
        ),
        UsageCase(
            name='place',
            references=(
                at('src/shop/api.py', 6, ReferenceContext.CALL),
                at('tests/test_models.py', 1, ReferenceContext.IMPORT),
                at('tests/test_models.py', 5, ReferenceContext.CALL),
            ),
        ),
        UsageCase(name='_round', references=()),
    ))

    @given(case=cases)
    def test_references_carry_location_and_context(
        self, shop: TargetedProject, *, case: UsageCase
    ) -> None:
        [usage] = find_symbol_usages(shop, case.name)

        assert Counter(usage.references) == Counter(case.references)

    @given(case=cases)
    def test_references_are_ordered_by_location(
        self, shop: TargetedProject, *, case: UsageCase
    ) -> None:
        [usage] = find_symbol_usages(shop, case.name)

        unordered = [pair for pair in pairwise(usage.references) if pair[0] > pair[1]]
        assert not unordered


class TestImportAliases:
    aliases = st.text(alphabet=ascii_lowercase, min_size=1, max_size=8).map('use_{}'.format)
    statements = st.sampled_from((
        ('from pkg.disk import load as {0}', '{0}()'),
        ('import pkg.disk as {0}', '{0}.load()'),
        ('from pkg import disk as {0}', '{0}.load()'),
    ))

    @given(alias=aliases, statement=statements)
    def test_call_through_an_alias_reaches_the_function(
        self, shared: TargetedProject, *, alias: str, statement: tuple[str, str]
    ) -> None:
        imported, called = (part.format(alias) for part in statement)
        project = replace_app(shared, f'{imported}\n{called}\n')

        assert find_app_uses(project) == Counter([at('pkg/app.py', 2, ReferenceContext.CALL)])


class TestShadowedImports:
    cases = st.sampled_from((
        ('def f(load):\n    load()\nload()\n', (4,)),
        ('def f(*, load=load):\n    return load\n', (2,)),
        ('def f(x: load) -> load:\n    load = x\n    load()\n', (2, 2)),
        ('async def f(*load):\n    await load()\n', ()),
        ('f = lambda load: load()\ng = lambda: load()\n', (3,)),
        ('def f(xs):\n    for load in xs:\n        load()\n', ()),
        ('def f(c):\n    with c as load:\n        load()\n', ()),
        ('def f():\n    try: ...\n    except E as load: load()\n', ()),
        ('def f(x):\n    match x:\n        case [*load]: load()\n', ()),
        ('def f():\n    def load(): ...\n    load()\n', ()),
        ('def f(load):\n    def g():\n        load()\n', ()),
        ('def f():\n    load()\ndef g(load): ...\n', (3,)),
        ('def f():\n    global load\n    load = load()\n', (4,)),
        ('def f(load):\n    def g():\n        global load\n        load()\n', (5,)),
        ('def f(load):\n    def g():\n        nonlocal load\n        load()\n', ()),
        ('class C:\n    load = 1\n    def f(self):\n        load()\n', (5,)),
        ('def f():\n    class C:\n        load = 1\n    load()\n', (5,)),
        ('x = [load() for load in load()]\nload()\n', (2, 3)),
        ('def f(xs):\n    [load := x for x in xs]\n    load()\n', ()),
        ('def f():\n    from pkg.disk import load\n    load()\n', (4,)),
        ('def f():\n    from pkg.network import load\n    load()\nload()\n', (5,)),
    ))

    @given(case=cases)
    def test_only_uses_of_the_import_are_reported(
        self, shared: TargetedProject, *, case: tuple[str, tuple[int, ...]]
    ) -> None:
        body, lines = case
        project = replace_app(shared, f'from pkg.disk import load\n{body}')

        uses = find_app_uses(project)

        assert Counter(item.line for item in uses.elements()) == Counter(lines)


class TestSymbolSelection:
    cases = st.sampled_from((
        SelectionCase(requested='load', selected=('pkg.disk.load', 'pkg.network.load')),
        SelectionCase(requested='pkg.network.load', selected=('pkg.network.load',)),
        SelectionCase(requested='save', selected=()),
    ))

    @given(case=cases)
    def test_requested_name_selects_matching_definitions(
        self, shared: TargetedProject, *, case: SelectionCase
    ) -> None:
        found = find_symbol_usages(shared, case.requested)

        assert {item.definition.qualified_name for item in found} == set(case.selected)

    def test_dunder_names_are_not_symbols(self, shop: TargetedProject) -> None:
        assert not find_symbol_usages(shop, '__all__')

    def test_readable_targets_are_scoped_beside_an_unreadable_one(
        self, broken: TargetedProject
    ) -> None:
        assert {scope.name for scope in broken.targets} == {'shop', 'shop.orders'}

    def test_unreadable_target_is_reported(self, broken: TargetedProject) -> None:
        [unreadable] = broken.unreadable

        assert unreadable.path == 'src/shop/broken.py'
