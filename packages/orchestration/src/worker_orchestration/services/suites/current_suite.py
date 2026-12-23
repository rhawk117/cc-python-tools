"""The project's test files as they are on disk now, whatever the audit recorded earlier.

An upgrade adds and removes test files, so measurements, weights and digests read the
project folder again instead of trusting the scanned scope.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from worker_orchestration.services.findings.module_location import ModuleLocator
from worker_orchestration.services.suites.examples import SuiteModuleSurvey
from worker_orchestration.services.suites.planning import PropertyPlacement
from worker_orchestration.services.suites.suite_map import SuiteMap

if TYPE_CHECKING:
    from pathlib import Path

    from worker_orchestration.adapters.repository import GitWorkspace
    from worker_orchestration.services.python_scope import PythonScope


def count_lines(text: str) -> int:
    return sum(bool(line.strip()) for line in text.splitlines())


@dataclass(slots=True, kw_only=True, frozen=True)
class CurrentSuite:
    workspace: GitWorkspace
    python_scope: PythonScope
    project_folder: Path

    @property
    def test_files(self) -> list[Path]:
        python_files = self.python_scope.iter_python_files(self.project_folder)
        return sorted(filter(self.python_scope.is_test_file, python_files))

    @property
    def test_paths(self) -> frozenset[str]:
        return frozenset(map(self.workspace.describe_relative, self.test_files))

    @property
    def surveys(self) -> list[SuiteModuleSurvey]:
        surveys = (
            SuiteModuleSurvey.read(path, self.workspace.describe_relative(path))
            for path in self.test_files
        )
        return list(filter(None, surveys))

    def count_lines(self) -> int:
        return sum(count_lines(path.read_text('utf-8')) for path in self.test_files)

    def create_map(self) -> SuiteMap:
        test_paths = self.test_paths
        return SuiteMap(
            root=self.workspace.root,
            test_paths=test_paths,
            module_locator=ModuleLocator(
                tracked_paths=self.workspace.list_tracked_paths(), test_paths=test_paths
            ),
        )

    def create_placement(self) -> PropertyPlacement:
        suite_map = self.create_map()
        return PropertyPlacement(
            test_paths=suite_map.test_paths,
            module_locator=suite_map.module_locator,
            test_sources={
                path: suite_map.read_source(path) for path in sorted(suite_map.test_paths)
            },
        )
