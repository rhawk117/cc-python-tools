from typing import TYPE_CHECKING

import pytest
from test_harness.schemas.config import ProjectConfig, SuitePaths
from worker_orchestration.services.python_scope import PythonScope

if TYPE_CHECKING:
    from pathlib import Path

    from test_harness.testing.repositories import SampleRepository
    from worker_orchestration.adapters.repository import GitWorkspace


class TestResolveScope:
    @pytest.fixture
    def python_scope(self, sample: SampleRepository, workspace: GitWorkspace) -> PythonScope:
        sample.write_files({
            '.gitignore': 'generated/\n',
            'generated/client.py': '',
            'vendor/library.py': '',
            '.github/release.py': '',
        })
        project = ProjectConfig(tests=SuitePaths(prune=('vendor',)))
        return PythonScope(workspace=workspace, project=project)

    def find_scope(self, python_scope: PythonScope, *targets: Path) -> set[str]:
        found = python_scope.resolve_scope(targets, None)
        assert isinstance(found, list)
        return set(map(python_scope.workspace.describe_relative, found))

    def test_hidden_pruned_and_ignored_folders_are_left_out(
        self, python_scope: PythonScope
    ) -> None:
        assert self.find_scope(python_scope) == {
            'src/demo/__init__.py',
            'src/demo/urls.py',
            'tests/unit/demo/test_urls.py',
        }

    def test_a_named_ignored_folder_is_read(self, python_scope: PythonScope) -> None:
        target = python_scope.workspace.root.joinpath('generated')

        assert self.find_scope(python_scope, target) == {'generated/client.py'}
