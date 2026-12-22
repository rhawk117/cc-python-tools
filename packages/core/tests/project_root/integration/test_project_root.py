"""Integration tests for keeping the tools' paths inside the project root."""

from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.exception import PathOutsideProjectError
from python_agent_tools_core.project_root import ProjectRoot
from python_agent_tools_core.testing.projects import ProjectBuilder

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def project(tmp_path: Path) -> ProjectBuilder:
    return ProjectBuilder(root=tmp_path / 'project')


@pytest.fixture
def outside(tmp_path: Path) -> ProjectBuilder:
    return ProjectBuilder(root=tmp_path / 'outside')


class TestResolve:
    depths = st.integers(min_value=1, max_value=5)

    @pytest.fixture
    def linked_project(self, project: ProjectBuilder, outside: ProjectBuilder) -> ProjectBuilder:
        project.write('keep.py')
        outside.write('secret.py')
        project.root.joinpath('link').symlink_to(outside.root)
        return project

    def assert_refused(self, root: Path, path: str) -> None:
        __tracebackhide__ = True
        with pytest.raises(PathOutsideProjectError) as caught:
            ProjectRoot(path=root).resolve(path)
        assert path in str(caught.value)

    def test_path_inside_the_root_resolves_to_its_file(self, project: ProjectBuilder) -> None:
        module = project.write('pkg/mod.py')

        assert ProjectRoot(path=project.root).resolve('pkg/mod.py') == module.resolve()

    @given(depth=depths)
    def test_dot_dot_path_out_of_the_root_is_refused(
        self, tmp_path_factory: pytest.TempPathFactory, *, depth: int
    ) -> None:
        root = tmp_path_factory.mktemp('project')

        self.assert_refused(root, '../' * depth + 'secret.py')

    def test_absolute_path_outside_the_root_is_refused(
        self, project: ProjectBuilder, outside: ProjectBuilder
    ) -> None:
        secret = outside.write('secret.py')

        self.assert_refused(project.root, str(secret))

    def test_symlink_leaving_the_root_is_refused(self, linked_project: ProjectBuilder) -> None:
        self.assert_refused(linked_project.root, 'link/secret.py')


class TestPythonFiles:
    skipped_folders = st.sampled_from(('.hidden', '.git', '.venv', '__pycache__'))
    listed_folders = st.sampled_from(('build', 'dist', 'node_modules', 'venv'))

    def find_python_files(self, root: Path, path: str) -> set[Path]:
        return set(ProjectRoot(path=root).python_files(path))

    def test_folder_expands_to_the_python_files_under_it(self, project: ProjectBuilder) -> None:
        first = project.write('src/a.py')
        second = project.write('src/pkg/b.py')
        project.write('src/notes.txt')

        found = self.find_python_files(project.root, 'src')

        assert found == {first.resolve(), second.resolve()}

    @given(folder=skipped_folders)
    def test_hidden_and_bytecode_folders_are_skipped(
        self, tmp_path_factory: pytest.TempPathFactory, *, folder: str
    ) -> None:
        project = ProjectBuilder(root=tmp_path_factory.mktemp('project'))
        visible = project.write('src/a.py')
        project.write(f'src/{folder}/x.py')

        found = self.find_python_files(project.root, 'src')

        assert found == {visible.resolve()}

    @given(folder=listed_folders)
    def test_folder_is_skipped_only_when_the_gitignore_lists_it(
        self, tmp_path_factory: pytest.TempPathFactory, *, folder: str
    ) -> None:
        project = ProjectBuilder(root=tmp_path_factory.mktemp('project'))
        visible = project.write('src/a.py')
        listed = project.write(f'src/{folder}/x.py')
        before = self.find_python_files(project.root, 'src')
        project.write('.gitignore', f'{folder}/\n')

        after = self.find_python_files(project.root, 'src')

        assert before == {visible.resolve(), listed.resolve()}
        assert after == {visible.resolve()}

    def test_explicit_hidden_folder_is_still_read(self, project: ProjectBuilder) -> None:
        hidden = project.write('.hidden/x.py')

        found = self.find_python_files(project.root, '.hidden')

        assert found == {hidden.resolve()}

    def test_python_file_path_is_returned_itself(self, project: ProjectBuilder) -> None:
        module = project.write('src/a.py')

        found = self.find_python_files(project.root, 'src/a.py')

        assert found == {module.resolve()}

    def test_other_file_path_has_no_python_files(self, project: ProjectBuilder) -> None:
        project.write('src/notes.txt')

        found = self.find_python_files(project.root, 'src/notes.txt')

        assert found == set()

    def test_symlinked_file_leaving_the_root_is_skipped(
        self, project: ProjectBuilder, outside: ProjectBuilder
    ) -> None:
        kept = project.write('src/a.py')
        project.root.joinpath('src/linked.py').symlink_to(outside.write('secret.py'))

        found = self.find_python_files(project.root, 'src')

        assert found == {kept.resolve()}

    def test_dangling_symlink_is_skipped(self, project: ProjectBuilder) -> None:
        kept = project.write('src/a.py')
        project.root.joinpath('src/.#a.py').symlink_to('missing')

        found = self.find_python_files(project.root, 'src')

        assert found == {kept.resolve()}
