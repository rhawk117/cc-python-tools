"""Integration tests for keeping the facts tools' paths inside the project root."""

from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.project_root import PathOutsideProjectError, ProjectRoot

from tests.facts.support.projects import ProjectBuilder

if TYPE_CHECKING:
    from pathlib import Path

    from pytest import TempPathFactory


def escape_path(depth: int) -> str:
    return '/'.join(['..'] * depth + ['secret.py'])


class TestResolve:
    @pytest.fixture
    def project(self, tmp_path: Path) -> ProjectBuilder:
        return ProjectBuilder(root=tmp_path / 'project')

    @pytest.fixture
    def outside(self, tmp_path: Path) -> ProjectBuilder:
        return ProjectBuilder(root=tmp_path / 'outside')

    def test_path_inside_the_root_resolves_to_its_file(self, project: ProjectBuilder) -> None:
        module = project.write('pkg/mod.py')

        assert ProjectRoot(path=project.root).resolve('pkg/mod.py') == module.resolve()

    @given(depth=st.integers(min_value=1, max_value=5))
    def test_dot_dot_path_out_of_the_root_is_refused(
        self, tmp_path_factory: TempPathFactory, *, depth: int
    ) -> None:
        root = tmp_path_factory.mktemp('project')
        relative = escape_path(depth)

        with pytest.raises(PathOutsideProjectError) as caught:
            ProjectRoot(path=root).resolve(relative)

        assert relative in str(caught.value)

    def test_absolute_path_outside_the_root_is_refused(
        self, project: ProjectBuilder, outside: ProjectBuilder
    ) -> None:
        project.write('keep.py')
        secret = str(outside.write('secret.py'))

        with pytest.raises(PathOutsideProjectError) as caught:
            ProjectRoot(path=project.root).resolve(secret)

        assert secret in str(caught.value)

    def test_symlink_leaving_the_root_is_refused(
        self, project: ProjectBuilder, outside: ProjectBuilder
    ) -> None:
        project.write('keep.py')
        outside.write('secret.py')
        (project.root / 'link').symlink_to(outside.root)

        with pytest.raises(PathOutsideProjectError) as caught:
            ProjectRoot(path=project.root).resolve('link/secret.py')

        assert 'link/secret.py' in str(caught.value)


class TestPythonFiles:
    @pytest.fixture
    def project(self, tmp_path: Path) -> ProjectBuilder:
        return ProjectBuilder(root=tmp_path / 'project')

    def test_folder_expands_to_the_python_files_under_it(self, project: ProjectBuilder) -> None:
        first = project.write('src/a.py')
        second = project.write('src/pkg/b.py')
        project.write('src/notes.txt')

        found = ProjectRoot(path=project.root).python_files('src')

        assert set(found) == {first.resolve(), second.resolve()}

    def test_hidden_and_ignored_folders_are_skipped(self, project: ProjectBuilder) -> None:
        visible = project.write('src/a.py')
        project.write('src/.hidden/x.py')
        project.write('src/__pycache__/y.py')
        project.write('src/node_modules/z.py')
        project.write('src/venv/w.py')

        found = ProjectRoot(path=project.root).python_files('src')

        assert set(found) == {visible.resolve()}

    def test_explicit_hidden_folder_is_still_read(self, project: ProjectBuilder) -> None:
        hidden = project.write('.hidden/x.py')

        found = ProjectRoot(path=project.root).python_files('.hidden')

        assert set(found) == {hidden.resolve()}

    def test_single_file_is_returned_only_when_it_is_python(self, project: ProjectBuilder) -> None:
        module = project.write('src/a.py')
        project.write('src/notes.txt')
        root = ProjectRoot(path=project.root)

        assert root.python_files('src/a.py') == (module.resolve(),)
        assert root.python_files('src/notes.txt') == ()

    def test_symlinked_file_leaving_the_root_is_skipped(
        self, project: ProjectBuilder, tmp_path: Path
    ) -> None:
        kept = project.write('src/a.py')
        secret = ProjectBuilder(root=tmp_path / 'outside').write('secret.py')
        (project.root / 'src' / 'linked.py').symlink_to(secret)

        found = ProjectRoot(path=project.root).python_files('src')

        assert set(found) == {kept.resolve()}
