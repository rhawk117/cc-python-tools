"""Builder for a temporary Python project: named files written under one root directory."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectBuilder:
    root: Path

    def write(self, relative: str, text: str = '') -> Path:
        target = self.root.joinpath(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
        return target
