"""The Python files a command works on, and which of them are tests.

A scope is the files changed since a revision, the files under the given paths, or the
whole repository. Hidden folders and the project's pruned folder names are skipped. Test
files are the ones the project's `.property-tests.yaml` include globs match, or the
test-harness defaults without one.
"""

from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING

from test_harness.discovery import SuiteFiles

from worker_orchestration.errors import MissingPathError, OutsideRepositoryError

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from test_harness.config import ProjectConfig

    from worker_orchestration.workspace.repository import GitWorkspace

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

    def is_visible_folder(self, name: str) -> bool:
        return not name.startswith('.') and name not in self.project.tests.prune

    def iter_python_files(self, target: Path) -> Iterator[Path]:
        if not target.is_dir():
            yield from filter(is_python_file, [target])
            return

        for folder, folder_names, file_names in target.walk():
            folder_names[:] = filter(self.is_visible_folder, sorted(folder_names))
            yield from filter(is_python_file, map(folder.joinpath, file_names))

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
