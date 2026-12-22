"""Paths and Python files the facts tools may read, held inside the project root."""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_tools_core.exception import PythonAgentToolsError

if TYPE_CHECKING:
    from collections.abc import Iterator

IGNORED_DIRECTORY_NAMES = frozenset({'__pycache__', 'build', 'dist', 'node_modules', 'venv'})


class PathOutsideProjectError(PythonAgentToolsError):
    def __init__(self, *, path: str) -> None:
        self.path = path
        super().__init__(
            f'{path} is outside the project root; the facts tools read only paths inside it.'
        )


def is_skipped_directory_name(name: str) -> bool:
    return name.startswith('.') or name in IGNORED_DIRECTORY_NAMES


def walk_python_files(base: Path, *, root: Path) -> Iterator[Path]:
    for directory, subdirectories, filenames in base.walk():
        subdirectories[:] = [name for name in subdirectories if not is_skipped_directory_name(name)]
        candidates = (directory.joinpath(name) for name in filenames if name.endswith('.py'))
        existing = filter(Path.is_file, candidates)
        yield from (path for path in existing if path.resolve().is_relative_to(root))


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
            return tuple(sorted(walk_python_files(target, root=self.resolved)))
        if target.suffix != '.py':
            return ()
        return (target,)
