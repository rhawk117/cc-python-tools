"""Per-module reference summaries and one symbol's references: counts, scope and ranking."""

import json
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import pytest
from python_agent_tools_core.services.project_root import ProjectRoot
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_facts_mcp.schemas.result_size import Detail, OutputOptions
from python_facts_mcp.services.calls.mapping import CallsRequest, map_calls, render_calls_document

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

SHOP = MappingProxyType({
    'pyproject.toml': '[project]\nname = "shop"\n',
    'src/shop/__init__.py': '',
    'src/shop/pricing.py': 'def price(total: int) -> int:\n    return total\n',
    'src/shop/cli.py': (
        'from shop.pricing import price\n\n\ndef main() -> int:\n    return price(0)\n'
    ),
})
CALLS = MappingProxyType({
    'pyproject.toml': '[project]\nname = "calls-project"\n',
    'src/pkg/alpha.py': (
        'from .beta import beta\nfrom .gamma import gamma\n\n\n'
        'def alpha() -> None:\n    beta()\n    gamma()\n'
    ),
    'src/pkg/beta.py': 'def beta() -> None:\n    return None\n',
    'src/pkg/gamma.py': 'def gamma() -> None:\n    return None\n',
})


def build_project(path: Path, files: Mapping[str, str]) -> ProjectRoot:
    builder = ProjectBuilder(root=path)
    for relative, text in files.items():
        builder.write(relative, text)

    return ProjectRoot(path=path)


def render(root: ProjectRoot, request: CallsRequest, detail: Detail) -> dict[str, Any]:
    return json.loads(render_calls_document(root, request, OutputOptions(detail=detail)))


class TestMapCalls:
    paths = ('src/shop/pricing.py',)
    modules_request = CallsRequest(paths=paths)
    symbol_request = CallsRequest(paths=paths, symbol='price')
    tested_shop = MappingProxyType({
        **SHOP,
        'tests/test_pricing.py': 'from shop.pricing import price\n',
    })

    @pytest.fixture
    def shop(self, tmp_path: Path) -> ProjectRoot:
        return build_project(tmp_path, SHOP)

    @pytest.fixture
    def tested_shop_project(self, tmp_path: Path) -> ProjectRoot:
        return build_project(tmp_path, self.tested_shop)

    def test_full_result_is_the_calls_report_as_json(self, shop: ProjectRoot) -> None:
        document = render(shop, self.modules_request, Detail.FULL)

        expected = map_calls(shop, self.modules_request).model_dump(mode='json')
        assert document['result'] == expected

    def test_full_symbol_result_is_the_references_report_as_json(self, shop: ProjectRoot) -> None:
        document = render(shop, self.symbol_request, Detail.FULL)

        expected = map_calls(shop, self.symbol_request).model_dump(mode='json')
        assert document['result'] == expected

    def test_full_calls_cover_the_given_paths(self, shop: ProjectRoot) -> None:
        calls = render(shop, self.modules_request, Detail.FULL)['result']

        [module] = calls['modules']
        assert module['metrics']['path'] == self.paths[0]

    def test_full_symbol_lists_its_references(self, shop: ProjectRoot) -> None:
        found = render(shop, self.symbol_request, Detail.FULL)['result']

        [symbol] = found['symbols']
        [imported, called] = symbol['references']
        assert imported == {'path': 'src/shop/cli.py', 'line': 1, 'context': 'import'}
        assert called == {'path': 'src/shop/cli.py', 'line': 5, 'context': 'call'}

    def test_test_files_importing_a_module_are_listed(
        self, tested_shop_project: ProjectRoot
    ) -> None:
        calls = render(tested_shop_project, self.modules_request, Detail.FULL)['result']

        [module] = calls['modules']
        [test_path] = module['metrics']['test_paths']
        assert test_path == 'tests/test_pricing.py'


class TestCallsSummary:
    paths = ('src/pkg',)

    @pytest.fixture
    def calls_project(self, tmp_path: Path) -> ProjectRoot:
        return build_project(tmp_path, CALLS)

    def test_default_summary_has_exact_ranking_narrowing_and_counts(
        self, calls_project: ProjectRoot
    ) -> None:
        request = CallsRequest(paths=self.paths)

        document = json.loads(render_calls_document(calls_project, request, OutputOptions()))

        assert document['detail'] == 'summary'
        assert document['budget'] == 4000
        assert not document['degraded']
        assert not document['truncated']
        assert document['tokens'] <= 4000
        assert document['result'] == {
            'counts': {
                'modules': 3,
                'symbol_categories': {'external': 2, 'internal_only': 0, 'unreferenced': 1},
                'unparsable': 0,
            },
            'modules': [
                {
                    'path': 'src/pkg/alpha.py',
                    'fan_in': 0,
                    'fan_out': 2,
                    'max_function_statements': 2,
                },
                {
                    'path': 'src/pkg/beta.py',
                    'fan_in': 1,
                    'fan_out': 0,
                    'max_function_statements': 1,
                },
                {
                    'path': 'src/pkg/gamma.py',
                    'fan_in': 1,
                    'fan_out': 0,
                    'max_function_statements': 1,
                },
            ],
            'top_referenced_symbols': [
                {'path': 'src/pkg/beta.py', 'name': 'beta', 'kind': 'function', 'references': 2},
                {'path': 'src/pkg/gamma.py', 'name': 'gamma', 'kind': 'function', 'references': 2},
            ],
            'narrowing': {'paths': ['src/pkg'], 'symbol': None, 'detail': 'full'},
        }

    def test_symbol_summary_has_exact_counts_and_narrowing(
        self, calls_project: ProjectRoot
    ) -> None:
        request = CallsRequest(paths=self.paths, symbol='beta')

        document = render(calls_project, request, Detail.SUMMARY)

        assert document['result'] == {
            'counts': {'symbols': 1, 'references': 2, 'unparsable': 0},
            'top_referenced_symbols': [
                {'path': 'src/pkg/beta.py', 'name': 'beta', 'kind': 'function', 'references': 2}
            ],
            'narrowing': {'paths': ['src/pkg'], 'symbol': 'beta', 'detail': 'full'},
        }


class TestSummarySymbolLimit:
    names = (*(f'symbol_{index:02}' for index in range(20)), 'zz_most_referenced')
    files = MappingProxyType({
        'pyproject.toml': '[project]\nname = "many-symbols"\n',
        'src/pkg/defs.py': '\n'.join(f'def {name}() -> None: ...' for name in names),
        'src/pkg/uses.py': '\n'.join([
            f'from .defs import {", ".join(names)}',
            'def use() -> None:',
            *(f'    {name}()' for name in names),
            '    zz_most_referenced()',
        ]),
    })

    @pytest.fixture
    def symbols_project(self, tmp_path: Path) -> ProjectRoot:
        return build_project(tmp_path, self.files)

    def test_summary_keeps_the_most_referenced_symbols_up_to_the_limit(
        self, symbols_project: ProjectRoot
    ) -> None:
        document = render(symbols_project, CallsRequest(paths=('src/pkg',)), Detail.SUMMARY)

        top_symbols = document['result']['top_referenced_symbols']
        assert document['detail'] == 'summary'
        assert document['truncated']
        assert not document['degraded']
        assert len(top_symbols) == 20
        assert top_symbols[0]['name'] == 'zz_most_referenced'
        assert document['result']['counts']['symbol_categories']['external'] == len(self.names)


class TestEqualModuleNames:
    files = MappingProxyType({
        'pyproject.toml': '[project]\nname = "workspace"\n',
        'packages/first/pyproject.toml': '',
        'packages/first/tests/test_shared.py': 'def first_helper() -> None: ...\n',
        'packages/second/pyproject.toml': '',
        'packages/second/tests/test_shared.py': 'def second_helper() -> None: ...\n',
    })
    left_out = MappingProxyType({
        'path': 'packages/first/tests/test_shared.py',
        'module': 'tests.test_shared',
        'kept_path': 'packages/second/tests/test_shared.py',
        'reason': 'another module has the same name',
    })
    symbol_request = CallsRequest(paths=('packages/first',), symbol='first_helper')

    @pytest.fixture
    def workspace(self, tmp_path: Path) -> ProjectRoot:
        return build_project(tmp_path, self.files)

    @pytest.fixture
    def shop(self, tmp_path: Path) -> ProjectRoot:
        return build_project(tmp_path, SHOP)

    def test_summary_names_the_left_out_and_the_kept_module(self, workspace: ProjectRoot) -> None:
        request = CallsRequest(paths=('packages/first',))

        result = render(workspace, request, Detail.SUMMARY)['result']

        assert result['left_out'] == [dict(self.left_out)]

    def test_symbol_of_a_left_out_module_is_reported_as_left_out(
        self, workspace: ProjectRoot
    ) -> None:
        result = render(workspace, self.symbol_request, Detail.SUMMARY)['result']

        assert result['defined_in_left_out'] == [self.left_out['path']]

    def test_counts_keep_the_left_out_definition(self, workspace: ProjectRoot) -> None:
        result = render(workspace, self.symbol_request, Detail.COUNTS)['result']

        assert result['defined_in_left_out'] == 1

    def test_project_without_equal_names_gains_no_field(self, shop: ProjectRoot) -> None:
        request = CallsRequest(paths=('src/shop',), symbol='price')

        result = render(shop, request, Detail.FULL)['result']

        assert set(result) == {'name', 'symbols', 'unparsable'}


class TestSummaryLeftOutLimit:
    packages = tuple(f'packages/package_{index:02}' for index in range(25))
    files = MappingProxyType({
        **SHOP,
        **dict.fromkeys((f'{package}/pyproject.toml' for package in packages), ''),
        **dict.fromkeys(
            (f'{package}/tests/test_shared.py' for package in packages),
            'def helper() -> None: ...\n',
        ),
    })
    modules_request = CallsRequest(paths=('src/shop', 'packages'))
    symbol_request = CallsRequest(paths=('packages',), symbol='helper')

    @pytest.fixture
    def workspace(self, tmp_path: Path) -> ProjectRoot:
        return build_project(tmp_path, self.files)

    def test_summary_lists_the_first_left_out_modules_beside_the_rankings(
        self, workspace: ProjectRoot
    ) -> None:
        full = render(workspace, self.modules_request, Detail.FULL)['result']

        document = render(workspace, self.modules_request, Detail.SUMMARY)

        result = document['result']
        assert document['detail'] == 'summary'
        assert document['truncated']
        assert not document['degraded']
        assert result['modules']
        assert result['top_referenced_symbols']
        assert len(full['left_out']) == 24
        assert result['left_out'] == full['left_out'][:20]
        assert result['counts']['left_out'] == 24

    def test_symbol_summary_cuts_both_left_out_lists_and_keeps_counts(
        self, workspace: ProjectRoot
    ) -> None:
        full = render(workspace, self.symbol_request, Detail.FULL)['result']

        document = render(workspace, self.symbol_request, Detail.SUMMARY)

        result = document['result']
        assert document['truncated']
        assert len(full['defined_in_left_out']) == 24
        assert result['left_out'] == full['left_out'][:20]
        assert result['defined_in_left_out'] == full['defined_in_left_out'][:20]
        assert result['counts']['left_out'] == 24
        assert result['counts']['defined_in_left_out'] == 24
