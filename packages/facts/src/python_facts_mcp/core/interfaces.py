"""The Protocols that detectors, collectors, report views and source readers meet."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    import ast
    from collections.abc import Iterator
    from pathlib import Path

    from python_agent_tools_core.services.project_root import ProjectRoot

    from python_facts_mcp.schemas.facts import AncestorChain, Fact
    from python_facts_mcp.schemas.result_size import DetailView
    from python_facts_mcp.schemas.sources import ParsedModule, SourceFile


@runtime_checkable
class NodeDetector(Protocol):
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]: ...


@runtime_checkable
class FactCollector(Protocol):
    def collect(self, module: ParsedModule) -> Iterator[Fact]: ...


@runtime_checkable
class DetailViews(Protocol):
    def build_full_view(self) -> DetailView: ...

    def build_summary_view(self) -> DetailView: ...

    def build_counts_view(self) -> DetailView: ...


@runtime_checkable
class SourceReader(Protocol):
    def read(self, root: ProjectRoot, path: Path) -> SourceFile: ...
