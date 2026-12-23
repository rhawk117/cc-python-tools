"""Paths and Python files the tools may read, held inside the project root."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from python_agent_tools_core.core.exception import PathOutsideProjectError
from python_agent_tools_core.services.gitignore import ProjectWalker
from python_agent_tools_core.services.project import PYPROJECT_NAME

if TYPE_CHECKING:
    from pathlib import Path

    from python_agent_tools_core.services.gitignore import IgnoreRules


def find_path_inside(root: Path, target: Path | str) -> Path | None:
    resolved_root = root.resolve()
    candidate = resolved_root.joinpath(target).resolve()
    if not candidate.is_relative_to(resolved_root):
        return None

    return candidate


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectRoot:
    path: Path

    @property
    def resolved(self) -> Path:
        return self.path.resolve()

    @property
    def walker(self) -> ProjectWalker:
        return ProjectWalker(root=self.resolved)

    def resolve(self, relative: str) -> Path:
        candidate = find_path_inside(self.path, relative)
        if candidate is None:
            raise PathOutsideProjectError(path=relative)
        return candidate

    def python_files(self, relative: str) -> tuple[Path, ...]:
        target = self.resolve(relative)
        if not target.is_file():
            return self.collect_files(target, '*.py')
        if target.suffix != '.py':
            return ()
        return (target,)

    def collect_pyproject_paths(self) -> tuple[Path, ...]:
        return self.collect_files(self.resolved, PYPROJECT_NAME)

    def get_ignore_file_rules(self, relative: str = '.') -> IgnoreRules:
        return self.walker.read_rules_in(self.resolve(relative))

    def collect_files(self, folder: Path, name_pattern: str) -> tuple[Path, ...]:
        root = self.resolved
        files = self.walker.iter_files(folder)
        named = (file for file in files if fnmatchcase(file.name, name_pattern) and file.is_file())
        return tuple(sorted(file for file in named if file.resolve().is_relative_to(root)))
