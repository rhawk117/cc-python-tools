"""The facts server over MCP: the three tools, their arguments and their sized replies."""

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

import anyio
import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.services.project_root import ProjectRoot
from python_facts_mcp.services.calls.mapping import CallsRequest, map_calls
from python_facts_mcp.services.facts.collecting import FactsRequest, collect_facts
from python_facts_mcp.testing.server import (
    CALLS_TOOL,
    CITATIONS_TOOL,
    ENVELOPE_KEYS,
    FACTS_TOOL,
    SHOP,
    SHOP_CALLS,
    SHOP_WORKSPACE,
    ProjectClient,
    build_project,
    find_input_schemas,
    start_server,
    text_of,
)

if TYPE_CHECKING:
    from pathlib import Path

    from python_facts_mcp.testing.server import CallCase

TOOL_NAMES = frozenset({FACTS_TOOL, CALLS_TOOL, CITATIONS_TOOL})
MINIMUM_BUDGET = 256


@pytest.fixture(scope='module')
def shop(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_project(tmp_path_factory.mktemp('shop'), SHOP)


@pytest.fixture(scope='module')
def shop_client(shop: Path) -> ProjectClient:
    return ProjectClient(declared=str(shop))


@dataclass(slots=True, kw_only=True, frozen=True)
class SchemaCase:
    tool: str
    arguments: frozenset[str]
    required: frozenset[str]


class TestServedTools:
    cases = st.sampled_from((
        SchemaCase(
            tool=FACTS_TOOL,
            arguments=frozenset({'paths', 'with_function_shapes', 'detail', 'budget'}),
            required=frozenset({'paths'}),
        ),
        SchemaCase(
            tool=CALLS_TOOL,
            arguments=frozenset({'paths', 'symbol', 'detail', 'budget'}),
            required=frozenset({'paths'}),
        ),
        SchemaCase(
            tool=CITATIONS_TOOL, arguments=frozenset({'path', 'text'}), required=frozenset()
        ),
    ))

    @given(case=cases)
    def test_tool_takes_the_earlier_arguments(self, *, case: SchemaCase) -> None:
        schema = find_input_schemas()[case.tool]

        assert frozenset(schema['properties']) == case.arguments
        assert frozenset(schema.get('required', ())) == case.required

    @given(tool=st.sampled_from((FACTS_TOOL, CALLS_TOOL)))
    def test_summary_and_4000_tokens_are_the_described_defaults(self, *, tool: str) -> None:
        properties = find_input_schemas()[tool]['properties']

        assert properties['detail']['default'] == 'summary'
        assert properties['budget']['default'] == 4000
        assert properties['budget']['minimum'] == MINIMUM_BUDGET
        assert 'steps down from full to summary' in properties['detail']['description']
        assert 'Estimated response size in tokens' in properties['budget']['description']


class TestStartedServer:
    def test_module_serves_the_three_tools_over_stdio(self, shop: Path) -> None:
        started = anyio.run(start_server, shop)

        assert started.name == 'python-facts-mcp'
        assert started.tools == TOOL_NAMES
        assert started.document['passed']
        assert started.document['workspace'] == dict(SHOP_WORKSPACE)


@dataclass(slots=True, kw_only=True, frozen=True)
class CoverageCase:
    paths: tuple[str, ...]
    reported: tuple[str, ...]


class TestCollectFacts:
    cases = st.sampled_from((
        CoverageCase(paths=('src/shop/pricing.py',), reported=('src/shop/pricing.py',)),
        CoverageCase(
            paths=('src/shop', 'src/shop/pricing.py'),
            reported=('src/shop/__init__.py', 'src/shop/cli.py', 'src/shop/pricing.py'),
        ),
    ))

    @given(case=cases)
    def test_full_result_is_the_facts_report_of_the_paths(
        self, shop: Path, shop_client: ProjectClient, *, case: CoverageCase
    ) -> None:
        arguments = {'paths': list(case.paths), 'detail': 'full'}

        result = shop_client.read(FACTS_TOOL, arguments)['result']

        request = FactsRequest(paths=case.paths)
        assert result == collect_facts(ProjectRoot(path=shop), request).model_dump(mode='json')
        reported = Counter(module['path'] for module in result['modules'])
        assert reported == Counter(case.reported)

    @given(requested=st.booleans())
    def test_function_shapes_are_reported_only_on_request(
        self, shop_client: ProjectClient, *, requested: bool
    ) -> None:
        arguments = {'paths': ['src/shop/pricing.py'], 'detail': 'full'}
        if requested:
            arguments['with_function_shapes'] = True

        module = shop_client.read(FACTS_TOOL, arguments)['result']['modules'][0]

        assert ('function_shape' in module['counts']) is requested


class TestSizedFacts:
    @pytest.fixture
    def client(self, tmp_path: Path) -> ProjectClient:
        files = {
            'pyproject.toml': SHOP['pyproject.toml'],
            '.gitignore': 'build/\n',
            'build/generated.py': '# generated\n',
            **{f'src/pkg/module_{index:02}.py': '' for index in range(21)},
        }
        return ProjectClient(declared=str(build_project(tmp_path, files)))

    def test_default_is_a_truncated_summary_within_4000_tokens(self, client: ProjectClient) -> None:
        document = client.read(FACTS_TOOL, {'paths': ['src/pkg']})

        assert frozenset(document) == ENVELOPE_KEYS
        assert document['detail'] == 'summary'
        assert document['budget'] == 4000
        assert document['truncated']
        assert not document['degraded']
        assert document['tokens'] <= 4000
        assert document['result']['counts']['modules'] == 21
        assert len(document['result']['modules']) == 20
        assert document['result']['narrowing'] == {
            'paths': ['src/pkg'],
            'detail': 'full',
            'with_function_shapes': False,
        }

    def test_counts_detail_fits_the_minimum_budget(self, client: ProjectClient) -> None:
        arguments = {'paths': ['src/pkg'], 'detail': 'counts', 'budget': MINIMUM_BUDGET}

        document = client.read(FACTS_TOOL, arguments)

        assert document['detail'] == 'counts'
        assert not document['degraded']
        assert document['tokens'] <= MINIMUM_BUDGET

    def test_a_file_named_inside_a_skipped_directory_is_reported(
        self, client: ProjectClient
    ) -> None:
        arguments = {'paths': ['build/generated.py'], 'detail': 'full'}

        result = client.read(FACTS_TOOL, arguments)['result']

        [module] = result['modules']
        assert module['path'] == 'build/generated.py'


class TestMapCalls:
    paths = ('src/shop/pricing.py',)
    symbols = st.sampled_from((None, 'price'))
    padded_symbols = st.sampled_from(('price', '  price  ', '\tprice\n'))

    @given(symbol=symbols)
    def test_full_result_is_the_call_map_report(
        self, shop: Path, shop_client: ProjectClient, *, symbol: str | None
    ) -> None:
        arguments = {'paths': list(self.paths), 'symbol': symbol, 'detail': 'full'}

        result = shop_client.read(CALLS_TOOL, arguments)['result']

        request = CallsRequest(paths=self.paths, symbol=symbol)
        assert result == map_calls(ProjectRoot(path=shop), request).model_dump(mode='json')

    @given(symbol=padded_symbols)
    def test_symbol_is_read_without_its_surrounding_space(
        self, shop_client: ProjectClient, *, symbol: str
    ) -> None:
        arguments = {'paths': list(self.paths), 'symbol': symbol}

        result = shop_client.read(CALLS_TOOL, arguments)['result']

        assert result['narrowing']['symbol'] == 'price'
        assert result['counts'] == {'symbols': 1, 'references': 2, 'unparsable': 0}

    @given(detail=st.sampled_from(('full', 'summary', 'counts')))
    def test_every_detail_level_carries_the_workspace(
        self, shop_client: ProjectClient, *, detail: str
    ) -> None:
        arguments = {'paths': list(self.paths), 'detail': detail}

        document = shop_client.read(CALLS_TOOL, arguments)

        assert frozenset(document) == ENVELOPE_KEYS
        assert document['detail'] == detail
        assert document['workspace'] == dict(SHOP_WORKSPACE)

    def test_a_budget_under_the_minimum_is_a_tool_error(self, shop_client: ProjectClient) -> None:
        arguments = {'paths': list(self.paths), 'budget': MINIMUM_BUDGET - 1}

        result = shop_client.call(CALLS_TOOL, arguments)

        assert result.is_error
        assert str(MINIMUM_BUDGET) in text_of(result)


class TestDocumentThatCannotFit:
    @pytest.fixture
    def client(self, tmp_path: Path) -> ProjectClient:
        members = (f'packages/member_{index:02}' for index in range(60))
        files = dict(SHOP)
        for member in members:
            files[f'{member}/pyproject.toml'] = '[project]\nname = "member"\n'
            files[f'{member}/src/empty.py'] = ''

        return ProjectClient(declared=str(build_project(tmp_path, files)))

    def test_counts_over_the_budget_is_a_tool_error(self, client: ProjectClient) -> None:
        arguments = {'paths': ['src/shop'], 'budget': MINIMUM_BUDGET}

        result = client.call(CALLS_TOOL, arguments)

        assert result.is_error
        assert 'does not fit' in text_of(result)


@pytest.fixture(scope='module')
def bare_client(tmp_path_factory: pytest.TempPathFactory) -> ProjectClient:
    files = {name: text for name, text in SHOP.items() if name != 'pyproject.toml'}
    root = build_project(tmp_path_factory.mktemp('bare'), files)
    return ProjectClient(declared=str(root))


class TestProjectWithoutPyproject:
    @given(case=st.sampled_from(SHOP_CALLS))
    def test_tool_still_answers(self, bare_client: ProjectClient, *, case: CallCase) -> None:
        document = bare_client.read(case.tool, dict(case.arguments))

        assert not document['workspace']['source_roots']


class TestUnindexedPackage:
    @pytest.fixture
    def client(self, tmp_path: Path) -> ProjectClient:
        files = {**SHOP, 'src/shop/cli.py': 'import vendored\n', 'src/vendored/data.txt': ''}
        return ProjectClient(declared=str(build_project(tmp_path, files)))

    def test_imported_folder_without_modules_is_reported(self, client: ProjectClient) -> None:
        document = client.read(CITATIONS_TOOL, {'path': 'REVIEW.md'})

        [package] = document['workspace']['unindexed_packages']
        assert package == {'name': 'vendored', 'directory': 'src/vendored'}
