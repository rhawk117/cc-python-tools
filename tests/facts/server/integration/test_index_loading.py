"""A loaded project index answers a call without the project's Python files being read again."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.calls.mapping import CallsRequest, map_calls, map_indexed_calls
from python_facts_mcp.diagnostics import describe_workspace
from python_facts_mcp.imports import load_project_index
from python_facts_mcp.project_root import ProjectRoot

from tests.facts.support.server import SHOP, build_project

if TYPE_CHECKING:
    from collections.abc import Mapping

    from pydantic import JsonValue
    from python_facts_mcp.calls.projections import CallsReport, SymbolReferencesReport
    from python_facts_mcp.imports import ProjectIndex

PROJECT = MappingProxyType({
    **SHOP,
    'src/shop/extras.py': 'import vendored\n',
    'src/vendored/data.txt': '',
})
PATHS = ('src/shop/pricing.py',)
SYMBOLS = (None, 'price')


@dataclass(slots=True, kw_only=True, frozen=True)
class OverwrittenProject:
    root: ProjectRoot
    index: ProjectIndex
    reports: Mapping[str | None, CallsReport | SymbolReferencesReport]
    workspace: dict[str, JsonValue]


@pytest.fixture(scope='module')
def overwritten(tmp_path_factory: pytest.TempPathFactory) -> OverwrittenProject:
    root = ProjectRoot(path=build_project(tmp_path_factory.mktemp('overwritten'), PROJECT))
    index = load_project_index(root)
    reports = {
        symbol: map_calls(root, CallsRequest(paths=PATHS, symbol=symbol)) for symbol in SYMBOLS
    }
    workspace = describe_workspace(root, index.graph)
    build_project(root.path, {path: '' for path in PROJECT if path.endswith('.py')})
    return OverwrittenProject(
        root=root, index=index, reports=MappingProxyType(reports), workspace=workspace
    )


class TestLoadedIndex:
    symbols = st.sampled_from(SYMBOLS)

    @given(symbol=symbols)
    def test_call_map_comes_from_the_index(
        self, overwritten: OverwrittenProject, *, symbol: str | None
    ) -> None:
        request = CallsRequest(paths=PATHS, symbol=symbol)

        report = map_indexed_calls(overwritten.root, overwritten.index, request)

        assert report == overwritten.reports[symbol]

    def test_workspace_comes_from_the_graph(self, overwritten: OverwrittenProject) -> None:
        workspace = describe_workspace(overwritten.root, overwritten.index.graph)

        assert workspace == overwritten.workspace
