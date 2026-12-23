"""The sized call map document: its envelope, levels of detail and token budget."""

import json
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.services.project_root import ProjectRoot
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_facts_mcp.core.exception import BudgetExceededError, InvalidBudgetError
from python_facts_mcp.schemas.result_size import MINIMUM_BUDGET, Detail, OutputOptions
from python_facts_mcp.services.calls.mapping import CallsRequest, render_calls_document

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

SHOP = MappingProxyType({
    'pyproject.toml': '[project]\nname = "shop"\n',
    'src/shop/__init__.py': '',
    'src/shop/pricing.py': 'def price(total: int) -> int:\n    return total\n',
})


def build_project(path: Path, files: Mapping[str, str]) -> ProjectRoot:
    builder = ProjectBuilder(root=path)
    for relative, text in files.items():
        builder.write(relative, text)

    return ProjectRoot(path=path)


def render(root: ProjectRoot, request: CallsRequest, options: OutputOptions) -> dict[str, Any]:
    return json.loads(render_calls_document(root, request, options))


class TestManyModules:
    request = CallsRequest(paths=('src/pkg',))
    files = MappingProxyType({
        'pyproject.toml': '[project]\nname = "many-calls"\n',
        **{f'src/pkg/module_{index:02}.py': '' for index in range(21)},
    })
    symbol_categories = MappingProxyType({'external': 0, 'internal_only': 0, 'unreferenced': 0})

    @pytest.fixture
    def many_modules(self, tmp_path: Path) -> ProjectRoot:
        return build_project(tmp_path, self.files)

    def test_many_modules_mark_the_summary_truncated_and_fit_the_budget(
        self, many_modules: ProjectRoot
    ) -> None:
        document = render(many_modules, self.request, OutputOptions())

        assert document['detail'] == 'summary'
        assert not document['degraded']
        assert document['truncated']
        assert document['tokens'] <= 4000
        assert document['result']['counts'] == {
            'modules': 21,
            'symbol_categories': self.symbol_categories,
            'unparsable': 0,
        }
        ranked = dict(enumerate(module['path'] for module in document['result']['modules']))
        assert ranked == {index: f'src/pkg/module_{index:02}.py' for index in range(20)}

    def test_counts_detail_fits_the_minimum_budget(self, many_modules: ProjectRoot) -> None:
        options = OutputOptions(detail=Detail.COUNTS, budget=MINIMUM_BUDGET)

        document = render(many_modules, self.request, options)

        assert document['detail'] == 'counts'
        assert document['budget'] == MINIMUM_BUDGET
        assert not document['degraded']
        assert not document['truncated']
        assert document['tokens'] <= MINIMUM_BUDGET
        assert document['result'] == {
            'modules': 21,
            'symbol_categories': self.symbol_categories,
            'unparsable': 0,
        }


@pytest.fixture(scope='module')
def shop(tmp_path_factory: pytest.TempPathFactory) -> ProjectRoot:
    return build_project(tmp_path_factory.mktemp('shop'), SHOP)


class TestSizedDocument:
    request = CallsRequest(paths=('src/shop/pricing.py',))

    @given(detail=st.sampled_from(Detail))
    def test_every_detail_returns_the_envelope_with_the_workspace(
        self, shop: ProjectRoot, *, detail: Detail
    ) -> None:
        options = OutputOptions(detail=detail, workspace={'source_roots': ['src']})

        document = render(shop, self.request, options)

        envelope = {'budget', 'degraded', 'detail', 'result', 'tokens', 'truncated', 'workspace'}
        assert set(document) == envelope
        assert document['workspace'] == {'source_roots': ['src']}

    def test_a_budget_under_the_minimum_is_an_error(self, shop: ProjectRoot) -> None:
        options = OutputOptions(budget=MINIMUM_BUDGET - 1)

        with pytest.raises(InvalidBudgetError) as caught:
            render_calls_document(shop, self.request, options)

        assert caught.value.minimum == MINIMUM_BUDGET

    def test_a_document_that_cannot_fit_as_counts_is_an_error(self, shop: ProjectRoot) -> None:
        options = OutputOptions(budget=MINIMUM_BUDGET, workspace={'text': 'word ' * 2000})

        with pytest.raises(BudgetExceededError):
            render_calls_document(shop, self.request, options)

    def test_summary_and_4000_tokens_are_the_defaults(self, shop: ProjectRoot) -> None:
        document = render(shop, self.request, OutputOptions())

        assert document['detail'] == 'summary'
        assert document['budget'] == 4000
