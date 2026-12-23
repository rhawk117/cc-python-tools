"""Integration tests for keeping the tools' paths inside the project root."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.core.exception import PathOutsideProjectError
from python_agent_tools_core.services.project_root import ProjectRoot, find_path_inside
from python_agent_tools_core.testing.projects import ProjectBuilder

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def project(tmp_path: Path) -> ProjectBuilder:
    return ProjectBuilder(root=tmp_path.joinpath('project'))


@pytest.fixture
def outside(tmp_path: Path) -> ProjectBuilder:
    return ProjectBuilder(root=tmp_path.joinpath('outside'))


@pytest.fixture
def secret(outside: ProjectBuilder) -> Path:
    return outside.write('secret.py')


class TestResolve:
    depths = st.integers(min_value=1, max_value=5)

    @pytest.fixture
    def module(self, project: ProjectBuilder) -> Path:
        return project.write('pkg/mod.py')

    @pytest.fixture
    def linked_project(self, project: ProjectBuilder, secret: Path) -> ProjectBuilder:
        project.write('keep.py')
        project.root.joinpath('link').symlink_to(secret.parent)
        return project

    def assert_refused(self, root: Path, path: str) -> None:
        with pytest.raises(PathOutsideProjectError) as caught:
            ProjectRoot(path=root).resolve(path)
        assert path in str(caught.value)

    def test_path_inside_the_root_resolves_to_its_file(
        self, project: ProjectBuilder, module: Path
    ) -> None:
        assert ProjectRoot(path=project.root).resolve('pkg/mod.py') == module.resolve()

    @given(depth=depths)
    def test_dot_dot_path_out_of_the_root_is_refused(
        self, tmp_path_factory: pytest.TempPathFactory, *, depth: int
    ) -> None:
        root = tmp_path_factory.mktemp('project')

        self.assert_refused(root, '../' * depth + 'secret.py')

    def test_absolute_path_outside_the_root_is_refused(
        self, project: ProjectBuilder, secret: Path
    ) -> None:
        self.assert_refused(project.root, str(secret))

    def test_symlink_leaving_the_root_is_refused(self, linked_project: ProjectBuilder) -> None:
        self.assert_refused(linked_project.root, 'link/secret.py')


class TestFindPathInside:
    @pytest.fixture
    def module(self, project: ProjectBuilder) -> Path:
        return project.write('pkg/mod.py')

    @pytest.fixture
    def linked_project(self, project: ProjectBuilder, secret: Path) -> ProjectBuilder:
        project.write('keep.py')
        project.root.joinpath('link').symlink_to(secret.parent)
        return project

    def test_path_inside_the_root_is_returned_resolved(
        self, project: ProjectBuilder, module: Path
    ) -> None:
        assert find_path_inside(project.root, 'pkg/mod.py') == module.resolve()

    def test_path_climbing_out_of_the_root_is_not_found(self, project: ProjectBuilder) -> None:
        assert find_path_inside(project.root, '../secret.py') is None

    def test_absolute_path_outside_the_root_is_not_found(
        self, project: ProjectBuilder, secret: Path
    ) -> None:
        assert find_path_inside(project.root, secret) is None

    def test_symlink_leading_out_of_the_root_is_not_found(
        self, linked_project: ProjectBuilder
    ) -> None:
        assert find_path_inside(linked_project.root, 'link/secret.py') is None


class TestCollectPyprojectPaths:
    @pytest.fixture
    def workspace(self, project: ProjectBuilder) -> ProjectBuilder:
        project.write('.gitignore', 'build/\n')
        project.write('build/member/pyproject.toml')
        project.write('docs/pyproject.toml.md')
        return project

    @pytest.fixture
    def members(self, workspace: ProjectBuilder) -> set[Path]:
        return {
            workspace.write('pyproject.toml').resolve(),
            workspace.write('packages/member/pyproject.toml').resolve(),
        }

    @pytest.fixture
    def linked_workspace(
        self, workspace: ProjectBuilder, outside: ProjectBuilder
    ) -> ProjectBuilder:
        workspace.root.joinpath('pyproject.toml').symlink_to(outside.write('pyproject.toml'))
        return workspace

    def test_every_member_is_found_outside_ignored_folders(
        self, workspace: ProjectBuilder, members: set[Path]
    ) -> None:
        assert set(ProjectRoot(path=workspace.root).collect_pyproject_paths()) == members

    def test_link_leaving_the_root_is_left_out(self, linked_workspace: ProjectBuilder) -> None:
        assert ProjectRoot(path=linked_workspace.root).collect_pyproject_paths() == ()


class TestIgnoreFileRules:
    @pytest.fixture
    def root(self, project: ProjectBuilder) -> ProjectRoot:
        project.write('.gitignore', '*.log\n')
        project.write('src/.gitignore', '!keep.log\n')
        return ProjectRoot(path=project.root)

    def test_root_rules_join_the_defaults_and_the_root_file(self, root: ProjectRoot) -> None:
        rules = root.get_ignore_file_rules()

        assert rules.ignores(root.resolve('keep.log'), is_folder=False)
        assert rules.ignores(root.resolve('.venv'), is_folder=True)
        assert not rules.ignores(root.resolve('main.py'), is_folder=False)

    def test_folder_rules_add_its_own_file(self, root: ProjectRoot) -> None:
        rules = root.get_ignore_file_rules('src')

        assert rules.ignores(root.resolve('src/run.log'), is_folder=False)
        assert not rules.ignores(root.resolve('src/keep.log'), is_folder=False)

    def test_folder_outside_the_root_is_refused(self, root: ProjectRoot) -> None:
        with pytest.raises(PathOutsideProjectError):
            root.get_ignore_file_rules('..')


@dataclass(slots=True, kw_only=True, frozen=True)
class SourceTree:
    root: Path
    visible: Path
    nested: Path


def find_python_files(root: Path, path: str) -> set[Path]:
    return set(ProjectRoot(path=root).python_files(path))


@pytest.fixture
def sources(project: ProjectBuilder) -> set[Path]:
    project.write('src/notes.txt')
    return {
        project.write('src/a.py').resolve(),
        project.write('src/pkg/b.py').resolve(),
    }


class TestPythonFolders:
    skipped_folders = st.sampled_from(('.hidden', '.git', '.venv', '__pycache__'))
    listed_folders = st.sampled_from(('build', 'dist', 'node_modules', 'venv'))

    @pytest.fixture
    def hidden(self, project: ProjectBuilder) -> Path:
        return project.write('.hidden/x.py')

    def create_source_tree(
        self, factory: pytest.TempPathFactory, folder: str, *, gitignore: str = ''
    ) -> SourceTree:
        project = ProjectBuilder(root=factory.mktemp('project'))
        project.write('.gitignore', gitignore)
        return SourceTree(
            root=project.root,
            visible=project.write('src/a.py').resolve(),
            nested=project.write(f'src/{folder}/x.py').resolve(),
        )

    def test_folder_expands_to_the_python_files_under_it(
        self, project: ProjectBuilder, sources: set[Path]
    ) -> None:
        assert find_python_files(project.root, 'src') == sources

    @given(folder=skipped_folders)
    def test_hidden_and_bytecode_folders_are_skipped(
        self, tmp_path_factory: pytest.TempPathFactory, *, folder: str
    ) -> None:
        tree = self.create_source_tree(tmp_path_factory, folder)

        assert find_python_files(tree.root, 'src') == {tree.visible}

    @given(folder=listed_folders)
    def test_folder_is_skipped_only_when_the_gitignore_lists_it(
        self, tmp_path_factory: pytest.TempPathFactory, *, folder: str
    ) -> None:
        unlisted = self.create_source_tree(tmp_path_factory, folder)
        listed = self.create_source_tree(tmp_path_factory, folder, gitignore=f'{folder}/\n')

        kept_unlisted = find_python_files(unlisted.root, 'src')
        kept_listed = find_python_files(listed.root, 'src')

        assert kept_unlisted == {unlisted.visible, unlisted.nested}
        assert kept_listed == {listed.visible}

    def test_explicit_hidden_folder_is_still_read(
        self, project: ProjectBuilder, hidden: Path
    ) -> None:
        assert find_python_files(project.root, '.hidden') == {hidden.resolve()}


class TestPythonFiles:
    @pytest.fixture
    def module(self, project: ProjectBuilder) -> Path:
        return project.write('src/a.py')

    @pytest.fixture
    def module_beside_outside_link(
        self, project: ProjectBuilder, module: Path, secret: Path
    ) -> Path:
        project.root.joinpath('src/linked.py').symlink_to(secret)
        return module

    @pytest.fixture
    def module_beside_dangling_link(self, project: ProjectBuilder, module: Path) -> Path:
        project.root.joinpath('src/.#a.py').symlink_to('missing')
        return module

    def test_python_file_path_is_returned_itself(
        self, project: ProjectBuilder, module: Path
    ) -> None:
        assert find_python_files(project.root, 'src/a.py') == {module.resolve()}

    @pytest.mark.usefixtures('sources')
    def test_other_file_path_has_no_python_files(self, project: ProjectBuilder) -> None:
        assert find_python_files(project.root, 'src/notes.txt') == set()

    def test_symlinked_file_leaving_the_root_is_skipped(
        self, project: ProjectBuilder, module_beside_outside_link: Path
    ) -> None:
        found = find_python_files(project.root, 'src')

        assert found == {module_beside_outside_link.resolve()}

    def test_dangling_symlink_is_skipped(
        self, project: ProjectBuilder, module_beside_dangling_link: Path
    ) -> None:
        found = find_python_files(project.root, 'src')

        assert found == {module_beside_dangling_link.resolve()}
