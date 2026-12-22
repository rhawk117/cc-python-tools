"""The workspace value of a reply: the source roots and the packages the index left out."""

from dataclasses import asdict
from typing import TYPE_CHECKING

from python_facts_mcp.imports import SourceLayout, unindexed_packages_for
from python_facts_mcp.parsing.sources import display_path

if TYPE_CHECKING:
    from pydantic import JsonValue
    from python_agent_tools_core.project_root import ProjectRoot

    from python_facts_mcp.imports import ImportGraph


def describe_workspace(root: ProjectRoot, graph: ImportGraph) -> dict[str, JsonValue]:
    source_roots = SourceLayout(project_root=root).list_member_source_roots()
    return {
        'source_roots': [display_path(root, path) for path in source_roots],
        'fallback_diagnostics': [],
        'unindexed_packages': [asdict(package) for package in unindexed_packages_for(root, graph)],
    }
