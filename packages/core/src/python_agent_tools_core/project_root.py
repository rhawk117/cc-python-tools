"""Paths and Python files the tools may read, held inside the project root."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_agent_tools_core.exception import PathOutsideProjectError
from python_agent_tools_core.gitignore import ProjectWalker

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectRoot:
    path: Path

    @property
    def resolved(self) -> Path:
        return self.path.resolve()

    def resolve(self, relative: str) -> Path:
        root = self.resolved
        candidate = root.joinpath(relative).resolve()
        if not candidate.is_relative_to(root):
            raise PathOutsideProjectError(path=relative)
        return candidate

    def python_files(self, relative: str) -> tuple[Path, ...]:
        target = self.resolve(relative)
        if not target.is_file():
            return self.walk_python_files(target)
        if target.suffix != '.py':
            return ()
        return (target,)

    def walk_python_files(self, folder: Path) -> tuple[Path, ...]:
        root = self.resolved
        files = ProjectWalker(root=root).iter_files(folder)
        existing = (file for file in files if file.suffix == '.py' and file.is_file())
        return tuple(sorted(file for file in existing if file.resolve().is_relative_to(root)))
