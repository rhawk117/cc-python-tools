"""Facts collected from every file under the requested paths, and their sized document."""

import json
import textwrap
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.services.project_root import ProjectRoot
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_facts_mcp.schemas.result_size import MINIMUM_BUDGET, Detail, OutputOptions
from python_facts_mcp.services.facts.collecting import (
    FactsRequest,
    collect_facts,
    render_facts_document,
)
from python_facts_mcp.services.parsing.sources import load_sources

if TYPE_CHECKING:
    from pathlib import Path

    from python_facts_mcp.schemas.sources import LoadedSources

EVERY_COLLECTOR = textwrap.dedent("""\
    '''Docstring.'''

    import asyncio

    CACHE = []  # comment


    class Store:
        @staticmethod
        def load(items):
            del items


    async def run(value: Any):
        try:
            await asyncio.to_thread(print)
        except Exception:
            while True:
                pass
""")
EXPECTED_KINDS = frozenset({
    'any_annotation',
    'asyncio_to_thread',
    'comment',
    'del_statement',
    'docstring',
    'exception_base_handler',
    'mutable_module_global',
    'staticmethod',
    'try_block',
    'while_true',
})
SHAPE_KINDS = frozenset({'function_shape', 'mutable_default'})
LOADER = textwrap.dedent("""\
    # loader
    def load(items=[]):  # cache
        '''Return the items.'''
        return items


    del load
""")


def create_project(root: Path, files: dict[str, str]) -> ProjectRoot:
    builder = ProjectBuilder(root=root)
    for relative, text in files.items():
        builder.write(relative, text)

    return ProjectRoot(path=root)


def create_collector_project(root: Path, paths: set[str]) -> ProjectRoot:
    return create_project(root, dict.fromkeys(paths, EVERY_COLLECTOR))


def list_paths(root: ProjectRoot, *paths: str) -> dict[str, dict[int, str]]:
    report = collect_facts(root, FactsRequest(paths=paths))
    return {
        'parsed': dict(enumerate(module.path for module in report.modules)),
        'unparsable': dict(enumerate(source.path for source in report.unparsable)),
    }


def pick_level(document: dict[str, Any]) -> dict[str, Any]:
    return {key: document[key] for key in ('detail', 'degraded', 'truncated')}


def render_document(root: ProjectRoot, options: OutputOptions) -> dict[str, Any]:
    request = FactsRequest(paths=('pkg',))
    return json.loads(render_facts_document(collect_facts(root, request), request, options))


class TestCollectFacts:
    module_paths = st.sets(
        st.sampled_from(('pkg/a.py', 'pkg/b.py', 'pkg/c.py', 'pkg/deep/d.py')), min_size=1
    )

    @pytest.fixture
    def shop(self, tmp_path: Path) -> ProjectRoot:
        files = {
            'shop/cli.py': '',
            'shop/pricing.py': 'def price(items=[]):\n    return items\n',
            '.gitignore': 'build/\n',
            'build/broken.py': 'class (:\n',
            'build/generated.py': '# generated\n',
        }
        return create_project(tmp_path, files)

    @pytest.fixture
    def index_without_build(self, shop: ProjectRoot) -> LoadedSources:
        return load_sources(shop, ('.',))

    @given(paths=module_paths)
    def test_folder_reports_every_collectors_facts_for_each_file(
        self, tmp_path_factory: pytest.TempPathFactory, *, paths: set[str]
    ) -> None:
        root = create_collector_project(tmp_path_factory.mktemp('project'), paths)

        report = collect_facts(root, FactsRequest(paths=('pkg',)))

        kinds = {module.path: frozenset(module.counts) for module in report.modules}
        assert kinds == dict.fromkeys(paths, EXPECTED_KINDS)

    def test_function_shapes_are_reported_on_request(self, shop: ProjectRoot) -> None:
        request = FactsRequest(paths=('shop/pricing.py',), with_function_shapes=True)

        module = collect_facts(shop, request).modules[0]

        assert set(module.counts) == SHAPE_KINDS

    def test_function_shapes_are_left_out_by_default(self, shop: ProjectRoot) -> None:
        module = collect_facts(shop, FactsRequest(paths=('shop/pricing.py',))).modules[0]

        assert SHAPE_KINDS.isdisjoint(module.counts)

    def test_overlapping_paths_report_each_module_once(self, shop: ProjectRoot) -> None:
        reported = list_paths(shop, 'shop/pricing.py', 'shop', './shop/cli.py')

        assert reported['parsed'] == {0: 'shop/cli.py', 1: 'shop/pricing.py'}

    def test_excluded_folder_named_beside_the_project_is_reported(self, shop: ProjectRoot) -> None:
        reported = list_paths(shop, '.', 'build')

        assert reported == {
            'parsed': {0: 'build/generated.py', 1: 'shop/cli.py', 2: 'shop/pricing.py'},
            'unparsable': {0: 'build/broken.py'},
        }

    def test_file_the_index_skips_is_still_read(
        self, shop: ProjectRoot, index_without_build: LoadedSources
    ) -> None:
        request = FactsRequest(paths=('.', 'build'))

        report = collect_facts(shop, request, index_without_build)

        assert report == collect_facts(shop, request)

    def test_missing_path_is_reported_once_with_its_reason(self, shop: ProjectRoot) -> None:
        report = collect_facts(shop, FactsRequest(paths=('gone.py', 'gone.py')))

        [source] = report.unparsable
        assert source.model_dump() == {
            'path': 'gone.py',
            'line': None,
            'message': 'gone.py does not exist',
        }


class TestCollectDeeplyNestedModule:
    @pytest.fixture
    def deep_project(self, tmp_path: Path) -> ProjectRoot:
        deep = 'total = ' + ' + '.join('1' * 3000)
        return create_project(tmp_path, {'deep.py': deep})

    def test_module_nested_too_deeply_is_unparsable(self, deep_project: ProjectRoot) -> None:
        report = collect_facts(deep_project, FactsRequest(paths=('deep.py',)))

        [source] = report.unparsable
        assert source.message == 'nested too deeply to walk'


class TestRenderFactsDocument:
    loader_counts = MappingProxyType({
        'modules': 2,
        'lines': 7,
        'facts': 4,
        'fact_kinds': {'comment': 2, 'del_statement': 1, 'docstring': 1},
        'unparsable': 0,
    })

    @pytest.fixture
    def loader_project(self, tmp_path: Path) -> ProjectRoot:
        return create_project(tmp_path, {'pkg/empty.py': '', 'pkg/loader.py': LOADER})

    @pytest.fixture
    def many_modules_project(self, tmp_path: Path) -> ProjectRoot:
        files = {f'pkg/module_{index:02}.py': '' for index in range(21)}
        return create_project(tmp_path, files)

    def test_default_summary_has_ranked_modules_narrowing_and_counts(
        self, loader_project: ProjectRoot
    ) -> None:
        document = render_document(loader_project, OutputOptions())

        assert document['result'] == {
            'counts': dict(self.loader_counts),
            'modules': [
                {'path': 'pkg/loader.py', 'lines': 7, 'facts': 4},
                {'path': 'pkg/empty.py', 'lines': 0, 'facts': 0},
            ],
            'narrowing': {'paths': ['pkg'], 'detail': 'full', 'with_function_shapes': False},
        }

    def test_full_result_is_the_facts_report(self, loader_project: ProjectRoot) -> None:
        document = render_document(loader_project, OutputOptions(detail=Detail.FULL))

        report = collect_facts(loader_project, FactsRequest(paths=('pkg',)))
        assert document['result'] == report.model_dump(mode='json')

    def test_counts_fit_the_minimum_budget(self, loader_project: ProjectRoot) -> None:
        options = OutputOptions(detail=Detail.COUNTS, budget=MINIMUM_BUDGET)

        document = render_document(loader_project, options)

        assert document['result'] == dict(self.loader_counts)

    def test_omitted_modules_mark_the_summary_truncated(
        self, many_modules_project: ProjectRoot
    ) -> None:
        document = render_document(many_modules_project, OutputOptions())

        listed = {module['path'] for module in document['result']['modules']}
        assert listed == {f'pkg/module_{index:02}.py' for index in range(20)}
        assert pick_level(document) == {'detail': 'summary', 'degraded': False, 'truncated': True}

    def test_result_over_the_limit_comes_back_at_a_lower_level(
        self, many_modules_project: ProjectRoot
    ) -> None:
        options = OutputOptions(detail=Detail.FULL, budget=MINIMUM_BUDGET)

        document = render_document(many_modules_project, options)

        assert pick_level(document) == {'detail': 'counts', 'degraded': True, 'truncated': True}
