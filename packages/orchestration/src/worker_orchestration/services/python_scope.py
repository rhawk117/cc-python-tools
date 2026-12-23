"""The Python files a command works on, and which of them are tests.

A scope is the files changed since a revision, the files under the given paths, or the
whole repository. Hidden folders, the project's prune patterns and whatever its .gitignore
files ignore are skipped. Test files are the ones the project's `.property-tests.yaml`
include globs match, or the test-harness defaults without one.
"""

from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_tools_core.services.gitignore import DEFAULT_IGNORE_PATTERNS, ProjectWalker
from test_harness.services.discovery import SuiteFiles

from worker_orchestration.core.exception import MissingPathError, OutsideRepositoryError

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from test_harness.schemas.config import ProjectConfig

    from worker_orchestration.adapters.repository import GitWorkspace

type ScopeProblem = MissingPathError | OutsideRepositoryError


def is_python_file(path: Path) -> bool:
    return path.suffix == '.py'


@dataclass(slots=True, kw_only=True, frozen=True)
class PythonScope:
    workspace: GitWorkspace
    project: ProjectConfig

    @property
    def suite_files(self) -> SuiteFiles:
        return SuiteFiles(root=self.workspace.root, paths=self.project.tests)

    def is_test_file(self, path: Path) -> bool:
        return self.suite_files.includes(path)

    @property
    def walker(self) -> ProjectWalker:
        patterns = (*DEFAULT_IGNORE_PATTERNS, *self.project.tests.prune)
        return ProjectWalker(root=self.workspace.root, default_patterns=patterns)

    def iter_python_files(self, target: Path) -> Iterator[Path]:
        files = self.walker.iter_files(target) if target.is_dir() else iter((target,))
        return filter(is_python_file, files)

    def resolve_scope(self, targets: Sequence[Path], base: str | None) -> list[Path] | ScopeProblem:
        if base is not None:
            return self.workspace.list_changed_python_files(base)

        resolved_targets = [self.workspace.resolve_inside(target) for target in targets] or [
            self.workspace.root
        ]
        if problem := next((item for item in resolved_targets if not isinstance(item, Path)), None):
            return problem

        target_paths = [item for item in resolved_targets if isinstance(item, Path)]
        python_files = chain.from_iterable(map(self.iter_python_files, target_paths))
        return sorted(set(python_files))
