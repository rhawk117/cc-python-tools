"""Module naming, binding collection and edge building for the import graph."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.services.project_root import ProjectRoot
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_facts_mcp.schemas.imports import ImportEdge, UnindexedPackage
from python_facts_mcp.services.imports import (
    SourceLayout,
    load_project_index,
    unindexed_packages_for,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from python_facts_mcp.schemas.imports import ImportGraph, ProjectIndex

PROJECT = MappingProxyType({
    'pyproject.toml': '',
    'src/shop/__init__.py': 'from shop.orders import place_order\n',
    'src/shop/orders.py': (
        'import json\n'
        'from . import pricing\n'
        'from .stock import reserve as hold\n'
        'from shop.audit.log import record\n'
        'import shop.stock as inventory\n'
    ),
    'src/shop/pricing.py': 'from fastapi import APIRouter\n',
    'src/shop/stock.py': 'def reserve(): ...\n',
    'src/shop/audit/__init__.py': 'from .log import *\n',
    'src/shop/audit/log.py': 'import shop.pricing\nfrom .. import stock\n',
    'tests/test_orders.py': 'from shop.orders import place_order\n',
})


@dataclass(slots=True, kw_only=True, frozen=True)
class NameCase:
    path: str
    name: str


@dataclass(slots=True, kw_only=True, frozen=True)
class DependencyCase:
    importer: str
    imported: tuple[str, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class FileRuleCase:
    path: str
    is_test: bool


def write_project(builder: ProjectBuilder, files: Mapping[str, str]) -> ProjectRoot:
    for relative, text in files.items():
        builder.write(relative, text)

    return ProjectRoot(path=builder.root)


def index_project(factory: pytest.TempPathFactory, files: Mapping[str, str]) -> ProjectIndex:
    builder = ProjectBuilder(root=factory.mktemp('project'))
    return load_project_index(write_project(builder, files))


@pytest.fixture(scope='module')
def graph(tmp_path_factory: pytest.TempPathFactory) -> ImportGraph:
    return index_project(tmp_path_factory, PROJECT).graph


@pytest.fixture(scope='module')
def layouts(tmp_path_factory: pytest.TempPathFactory) -> Mapping[str, SourceLayout]:
    projects = {
        'src': PROJECT,
        'flat': {'pyproject.toml': '', 'shop/__init__.py': '', 'shop/orders.py': ''},
        'workspace': {
            'pyproject.toml': '',
            'packages/first/pyproject.toml': '',
            'packages/first/src/first/module.py': '',
            'packages/second/pyproject.toml': '',
            'packages/second/second/module.py': '',
        },
    }
    builders = {key: ProjectBuilder(root=tmp_path_factory.mktemp(key)) for key in projects}
    return {
        key: SourceLayout(project_root=write_project(builders[key], files))
        for key, files in projects.items()
    }


@pytest.fixture(scope='module')
def test_file_flags(tmp_path_factory: pytest.TempPathFactory) -> Mapping[str, bool]:
    files = dict.fromkeys(
        (
            'tests/helpers.py',
            'src/shop/test/helpers.py',
            'src/shop/test_orders.py',
            'src/shop/orders_test.py',
            'src/shop/orders.py',
            'src/shop/contest.py',
        ),
        '',
    )
    graph = index_project(tmp_path_factory, files).graph
    return {ref.path: ref.is_test for ref in graph.modules.values()}


class TestSourceLayout:
    src_cases = st.sampled_from((
        NameCase(path='src/shop/__init__.py', name='shop'),
        NameCase(path='src/shop/audit/log.py', name='shop.audit.log'),
        NameCase(path='tests/test_orders.py', name='tests.test_orders'),
    ))
    flat_cases = st.sampled_from((
        NameCase(path='shop/__init__.py', name='shop'),
        NameCase(path='shop/orders.py', name='shop.orders'),
        NameCase(path='setup.py', name='setup'),
    ))
    workspace_cases = st.sampled_from((
        NameCase(path='packages/first/src/first/module.py', name='first.module'),
        NameCase(path='packages/second/second/module.py', name='second.module'),
        NameCase(
            path='packages/first/tests/test_module.py', name='packages.first.tests.test_module'
        ),
        NameCase(path='scripts/release.py', name='scripts.release'),
    ))

    @given(case=src_cases)
    def test_src_layout_names_start_below_src(
        self, layouts: Mapping[str, SourceLayout], *, case: NameCase
    ) -> None:
        assert layouts['src'].name_module(case.path) == case.name

    @given(case=flat_cases)
    def test_flat_layout_names_start_at_the_member(
        self, layouts: Mapping[str, SourceLayout], *, case: NameCase
    ) -> None:
        assert layouts['flat'].name_module(case.path) == case.name

    @given(case=workspace_cases)
    def test_deepest_base_names_a_workspace_module(
        self, layouts: Mapping[str, SourceLayout], *, case: NameCase
    ) -> None:
        assert layouts['workspace'].name_module(case.path) == case.name


class TestEdges:
    dependency_cases = st.sampled_from((
        DependencyCase(
            importer='shop.orders',
            imported=('shop.audit.log', 'shop.pricing', 'shop.stock'),
        ),
        DependencyCase(importer='shop', imported=('shop.orders',)),
        DependencyCase(importer='shop.audit', imported=('shop.audit.log',)),
        DependencyCase(importer='shop.audit.log', imported=('shop.pricing', 'shop.stock')),
        DependencyCase(importer='tests.test_orders', imported=('shop.orders',)),
    ))

    @given(case=dependency_cases)
    def test_dependencies_resolve_to_project_modules(
        self, graph: ImportGraph, *, case: DependencyCase
    ) -> None:
        assert set(graph.dependencies_of(case.importer)) == set(case.imported)

    def test_dependents_are_the_reverse_edges(self, graph: ImportGraph) -> None:
        assert set(graph.dependents_of('shop.pricing')) == {'shop.audit.log', 'shop.orders'}

    def test_edges_keep_the_first_import_line(self, graph: ImportGraph) -> None:
        edges = {edge for edge in graph.edges if edge.imported == 'shop.stock'}

        assert ImportEdge(importer='shop.orders', imported='shop.stock', line=3) in edges


class TestRelativeImports:
    depths = st.integers(min_value=1, max_value=4)

    def find_importer_dependencies(
        self, factory: pytest.TempPathFactory, packages: tuple[str, ...], level: int
    ) -> set[str]:
        depth = len(packages)
        files = {'/'.join((*packages[: size + 1], '__init__.py')): '' for size in range(depth)}
        files['/'.join((*packages, 'importer.py'))] = f'from {"." * level}target import value\n'
        for size in range(depth + 1):
            files['/'.join((*packages[:size], 'target.py'))] = 'value = 1\n'

        graph = index_project(factory, files).graph
        return set(graph.dependencies_of('.'.join((*packages, 'importer'))))

    @given(depth=depths, level=depths)
    @example(depth=2, level=4).via('two levels above the top-level package')
    def test_relative_import_reaches_only_modules_it_names(
        self, tmp_path_factory: pytest.TempPathFactory, *, depth: int, level: int
    ) -> None:
        packages = tuple(f'p{index}' for index in range(depth))

        found = self.find_importer_dependencies(tmp_path_factory, packages, level)

        kept = depth - level + 1
        expected = {'.'.join((*packages[:kept], 'target'))} if kept >= 1 else set()
        assert found == expected

    def test_root_level_module_reaches_its_sibling(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        files = {'orders.py': 'from . import pricing\n', 'pricing.py': ''}

        graph = index_project(tmp_path_factory, files).graph

        assert set(graph.dependencies_of('orders')) == {'pricing'}

    def test_climb_above_top_level_package_gives_no_link(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        files = {'pkg/__init__.py': '', 'pkg/mod.py': 'from .. import other\n', 'other.py': ''}

        graph = index_project(tmp_path_factory, files).graph

        assert set(graph.dependencies_of('pkg.mod')) == set()


class TestBindings:
    def test_aliased_from_import_binds_the_alias(self, graph: ImportGraph) -> None:
        bound = {item.local_name: item.bound_name for item in graph.bindings_in('shop.orders')}

        assert bound['hold'] == 'shop.stock.reserve'

    def test_aliased_import_binds_the_whole_module(self, graph: ImportGraph) -> None:
        bound = {item.local_name: item.bound_name for item in graph.bindings_in('shop.orders')}

        assert bound['inventory'] == 'shop.stock'

    def test_external_packages_exclude_project_packages(self, graph: ImportGraph) -> None:
        assert graph.external_packages == frozenset({'fastapi', 'json'})


class TestTestModules:
    cases = st.sampled_from((
        FileRuleCase(path='tests/helpers.py', is_test=True),
        FileRuleCase(path='src/shop/test/helpers.py', is_test=True),
        FileRuleCase(path='src/shop/test_orders.py', is_test=True),
        FileRuleCase(path='src/shop/orders_test.py', is_test=True),
        FileRuleCase(path='src/shop/orders.py', is_test=False),
        FileRuleCase(path='src/shop/contest.py', is_test=False),
    ))

    @given(case=cases)
    def test_module_refs_carry_the_test_file_rule(
        self, test_file_flags: Mapping[str, bool], *, case: FileRuleCase
    ) -> None:
        assert test_file_flags[case.path] is case.is_test


class TestLoadProjectIndex:
    files = MappingProxyType({
        'src/shop/__init__.py': '',
        'src/shop/orders.py': 'from shop import pricing\n',
        'src/shop/pricing.py': 'RATE = 2\n',
        'src/shop/broken.py': 'def broken(:\n',
    })

    @pytest.fixture
    def index(self, tmp_path_factory: pytest.TempPathFactory) -> ProjectIndex:
        return index_project(tmp_path_factory, self.files)

    def test_graph_covers_every_parsed_module(self, index: ProjectIndex) -> None:
        graphed = {ref.path for ref in index.graph.modules.values()}

        assert graphed == set(self.files) - {'src/shop/broken.py'}

    def test_unparsable_files_stay_in_the_sources(self, index: ProjectIndex) -> None:
        unreadable = {item.path for item in index.sources.unreadable}

        assert unreadable == {'src/shop/broken.py'}


class TestUnindexedPackages:
    files = MappingProxyType({
        'packages/member/pyproject.toml': '',
        'packages/member/src/member/module.py': 'import native\nimport fastapi\n',
        'packages/member/src/native/library.pyi': '',
    })

    @pytest.fixture
    def project_root(self, tmp_path_factory: pytest.TempPathFactory) -> ProjectRoot:
        builder = ProjectBuilder(root=tmp_path_factory.mktemp('project'))
        return write_project(builder, self.files)

    def test_imported_folder_without_indexed_modules_is_reported(
        self, project_root: ProjectRoot
    ) -> None:
        found = unindexed_packages_for(project_root, load_project_index(project_root).graph)

        assert set(found) == {
            UnindexedPackage(name='native', directory='packages/member/src/native')
        }
