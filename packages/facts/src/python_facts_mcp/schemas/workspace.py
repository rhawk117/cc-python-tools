"""The workspace value of a reply."""

from pydantic import BaseModel

from python_facts_mcp.schemas.imports import UnindexedPackage


class WorkspaceSummary(BaseModel, frozen=True):
    source_roots: tuple[str, ...]
    fallback_diagnostics: tuple[str, ...]
    unindexed_packages: tuple[UnindexedPackage, ...]
