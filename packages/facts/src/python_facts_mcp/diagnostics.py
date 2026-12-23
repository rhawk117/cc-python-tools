"""The workspace value of a reply: the source roots and the packages the index left out."""

from typing import TYPE_CHECKING

from pydantic import BaseModel

from python_facts_mcp.imports import SourceLayout, UnindexedPackage, unindexed_packages_for
from python_facts_mcp.parsing.sources import display_path

if TYPE_CHECKING:
    from python_agent_tools_core.services.project_root import ProjectRoot

    from python_facts_mcp.imports import ImportGraph


class WorkspaceSummary(BaseModel, frozen=True):
    source_roots: tuple[str, ...]
    fallback_diagnostics: tuple[str, ...]
    unindexed_packages: tuple[UnindexedPackage, ...]


def describe_workspace(root: ProjectRoot, graph: ImportGraph) -> WorkspaceSummary:
    source_roots = SourceLayout(project_root=root).list_member_source_roots()
    return WorkspaceSummary(
        source_roots=tuple(display_path(root, path) for path in source_roots),
        fallback_diagnostics=(),
        unindexed_packages=unindexed_packages_for(root, graph),
    )
