"""The workspace value of a reply: the source roots and the packages the index left out."""

from typing import TYPE_CHECKING

from python_facts_mcp.schemas.workspace import WorkspaceSummary
from python_facts_mcp.services.imports import SourceLayout, unindexed_packages_for
from python_facts_mcp.services.parsing.sources import display_path

if TYPE_CHECKING:
    from python_agent_tools_core.services.project_root import ProjectRoot

    from python_facts_mcp.schemas.imports import ImportGraph


def describe_workspace(root: ProjectRoot, graph: ImportGraph) -> WorkspaceSummary:
    source_roots = SourceLayout(project_root=root).list_member_source_roots()
    return WorkspaceSummary(
        source_roots=tuple(display_path(root, path) for path in source_roots),
        fallback_diagnostics=(),
        unindexed_packages=unindexed_packages_for(root, graph),
    )
