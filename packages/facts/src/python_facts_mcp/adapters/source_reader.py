"""Reading a cited source file in the encoding it declares."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_facts_mcp.services.parsing.sources import read_source

if TYPE_CHECKING:
    from pathlib import Path

    from python_agent_tools_core.services.project_root import ProjectRoot

    from python_facts_mcp.core.interfaces import SourceReader
    from python_facts_mcp.schemas.sources import SourceFile


@dataclass(slots=True, kw_only=True, frozen=True)
class EncodedSourceReader:
    def read(self, root: ProjectRoot, path: Path) -> SourceFile:
        return read_source(root, path)


def create_source_reader() -> SourceReader:
    return EncodedSourceReader()
