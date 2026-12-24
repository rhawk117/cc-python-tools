"""What the resolver asks uv for and how it reads uv's answer."""

from typing import TYPE_CHECKING

import pytest
from python_agent_tools_core.schemas.version import PythonVersion
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_upgrade.adapters.uv import UvResolver, find_dependency_files
from python_upgrade.core.exception import (
    MissingDependencyFileError,
    UnresolvedPackagesError,
    UvNotFoundError,
)
from python_upgrade.schemas.releases import Pin
from python_upgrade.testing.services import StandInUv

if TYPE_CHECKING:
    from pathlib import Path

VERSION = PythonVersion(text='3.15')
LOCK = """\
[[packages]]
name = "attrs"
version = "26.1.0"
index = "https://pypi.org/simple"

[[packages]]
name = "inhouse"
version = "1.0"
index = "https://packages.example.invalid/simple"

[[packages]]
name = "six"
version = "1.17.0"
vcs = { type = "git", url = "https://example.invalid/six" }

[[packages]]
name = "member"
directory = { path = "packages/member" }
"""


@pytest.fixture
def project(tmp_path: Path) -> ProjectBuilder:
    return ProjectBuilder(root=tmp_path.joinpath('project'))


@pytest.fixture
def stand_in_uv(tmp_path: Path) -> StandInUv:
    return StandInUv(folder=tmp_path)


class TestResolve:
    def test_only_releases_from_the_public_index_are_public(self, stand_in_uv: StandInUv) -> None:
        resolver = UvResolver(files=(), program=stand_in_uv.install(LOCK))
        pins = resolver.resolve(VERSION)
        assert not isinstance(pins, UnresolvedPackagesError)
        assert set(pins) == {
            Pin(name='attrs', version='26.1.0'),
            Pin(name='inhouse', version='1.0', is_public=False),
            Pin(name='six', version='1.17.0', is_public=False),
        }

    def test_every_group_and_extra_is_resolved(
        self, project: ProjectBuilder, stand_in_uv: StandInUv
    ) -> None:
        manifest = project.write(
            'pyproject.toml',
            '[project.optional-dependencies]\nfast = ["orjson"]\n'
            '[dependency-groups]\ndev = ["pytest"]\ndocs = ["sphinx"]\n',
        )
        UvResolver(files=(manifest,), program=stand_in_uv.install(LOCK)).resolve(VERSION)
        wanted = {'--all-extras', f'{manifest}:dev', f'{manifest}:docs', '3.15'}
        assert wanted - set(stand_in_uv.read_arguments()) == set()

    def test_a_failed_resolution_carries_what_uv_said(self, stand_in_uv: StandInUv) -> None:
        problem = UvResolver(files=(), program=stand_in_uv.install()).resolve(VERSION)
        assert isinstance(problem, UnresolvedPackagesError)
        assert 'no solution found' in problem.output

    def test_a_missing_uv_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(UvNotFoundError):
            UvResolver(files=(), program=str(tmp_path.joinpath('uv'))).resolve(VERSION)


class TestDependencyFiles:
    @pytest.fixture
    def workspace(self, project: ProjectBuilder) -> ProjectBuilder:
        project.write('pyproject.toml', '[tool.uv.workspace]\nmembers = ["packages/*"]\n')
        project.write('packages/box/pyproject.toml')
        project.write('packages/notes/README.md')
        project.write('requirements.txt')
        return project

    def test_workspace_members_are_read_with_the_root(self, workspace: ProjectBuilder) -> None:
        files = find_dependency_files(workspace.root)
        assert not isinstance(files, MissingDependencyFileError)
        assert set(files) == {
            workspace.root.joinpath('pyproject.toml'),
            workspace.root.joinpath('packages', 'box', 'pyproject.toml'),
        }

    def test_requirements_files_stand_in_for_a_missing_pyproject(
        self, project: ProjectBuilder
    ) -> None:
        requirements = project.write('requirements-dev.txt')
        files = find_dependency_files(project.root)
        assert not isinstance(files, MissingDependencyFileError)
        assert set(files) == {requirements}

    def test_a_folder_with_neither_is_refused(self, tmp_path: Path) -> None:
        assert isinstance(find_dependency_files(tmp_path), MissingDependencyFileError)
