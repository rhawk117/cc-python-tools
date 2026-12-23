"""A loaded project index answers a call without the project's Python files being read again."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.services.project_root import ProjectRoot
from python_facts_mcp.services.calls.mapping import CallsRequest, map_calls, map_indexed_calls
from python_facts_mcp.services.diagnostics import describe_workspace
from python_facts_mcp.services.facts.collecting import FactsRequest, collect_facts
from python_facts_mcp.services.imports import load_import_graph, load_project_index
from python_facts_mcp.testing.server import SHOP, build_project

if TYPE_CHECKING:
    from collections.abc import Mapping

    from python_facts_mcp.schemas.call_views import CallsReport, SymbolReferencesReport
    from python_facts_mcp.schemas.facts import FactsReport
    from python_facts_mcp.schemas.imports import ImportGraph, ProjectIndex
    from python_facts_mcp.schemas.workspace import WorkspaceSummary

PROJECT = MappingProxyType({
    **SHOP,
    'src/shop/extras.py': 'import vendored\n',
    'src/vendored/data.txt': '',
})
PATHS = ('src/shop/pricing.py',)
SYMBOLS = (None, 'price')
FACT_REQUESTS = tuple(
    FactsRequest(paths=paths, with_function_shapes=True)
    for paths in (PATHS, ('src',), ('src/shop', *PATHS))
)


@dataclass(slots=True, kw_only=True, frozen=True)
class OverwrittenProject:
    root: ProjectRoot
    index: ProjectIndex
    reports: Mapping[str | None, CallsReport | SymbolReferencesReport]
    workspace: WorkspaceSummary
    facts: Mapping[FactsRequest, FactsReport]
    streamed_graph: ImportGraph


@pytest.fixture(scope='module')
def overwritten(tmp_path_factory: pytest.TempPathFactory) -> OverwrittenProject:
    root = ProjectRoot(path=build_project(tmp_path_factory.mktemp('overwritten'), PROJECT))
    index = load_project_index(root)
    reports = {
        symbol: map_calls(root, CallsRequest(paths=PATHS, symbol=symbol)) for symbol in SYMBOLS
    }
    workspace = describe_workspace(root, index.graph)
    facts = {request: collect_facts(root, request) for request in FACT_REQUESTS}
    streamed_graph = load_import_graph(root)
    build_project(root.path, {path: '' for path in PROJECT if path.endswith('.py')})
    return OverwrittenProject(
        root=root,
        index=index,
        reports=MappingProxyType(reports),
        workspace=workspace,
        facts=MappingProxyType(facts),
        streamed_graph=streamed_graph,
    )


class TestLoadedIndex:
    symbols = st.sampled_from(SYMBOLS)
    fact_requests = st.sampled_from(FACT_REQUESTS)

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

    @given(request=fact_requests)
    def test_facts_come_from_the_indexed_sources(
        self, overwritten: OverwrittenProject, *, request: FactsRequest
    ) -> None:
        report = collect_facts(overwritten.root, request, overwritten.index.sources)

        assert report == overwritten.facts[request]

    def test_streamed_graph_matches_the_index(self, overwritten: OverwrittenProject) -> None:
        assert overwritten.streamed_graph == overwritten.index.graph
