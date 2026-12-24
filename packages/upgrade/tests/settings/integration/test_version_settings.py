"""Version settings found in the files of a project folder."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.schemas.version import PythonVersion
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_upgrade.services.settings import find_version_settings

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from python_upgrade.services.settings import VersionSetting


@dataclass(slots=True, kw_only=True, frozen=True)
class SettingCase:
    path: str
    line: str


class TestFindVersionSettings:
    stated = st.sampled_from((
        SettingCase(path='pyproject.toml', line='requires-python = ">=3.{minor}"'),
        SettingCase(path='pyproject.toml', line='target-version = "py3{minor}"'),
        SettingCase(path='pyproject.toml', line='"Programming Language :: Python :: 3.{minor}",'),
        SettingCase(path='.python-version', line='3.{minor}'),
        SettingCase(path='.python-version', line='3.{minor}t'),
        SettingCase(path='packages/box/ty.toml', line='python-version = "3.{minor}"'),
        SettingCase(path='Dockerfile', line='FROM python:3.{minor}-slim'),
        SettingCase(path='docker/api.Dockerfile', line='FROM python:3.{minor}.2-slim'),
        SettingCase(path='.github/workflows/ci.yml', line='          python-version: "3.{minor}"'),
        SettingCase(path='.github/workflows/ci.yml', line='          - "3.{minor}"'),
        SettingCase(path='tool.py', line='# requires-python = ">=3.{minor}"'),
        SettingCase(path='src/box.py', line='if sys.version_info >= (3, {minor}):'),
    ))
    unrelated = st.sampled_from((
        SettingCase(
            path='.github/workflows/ci.yml', line='      - uses: actions/checkout@v3.{minor}'
        ),
        SettingCase(path='pyproject.toml', line='version = "3.{minor}"'),
        SettingCase(path='src/box.py', line='RATIO = 3.{minor}'),
        SettingCase(path='notes.txt', line='python 3.{minor}'),
        SettingCase(path='.venv/pyvenv.cfg', line='python = 3.{minor}'),
    ))
    minors = st.integers(min_value=10, max_value=30)

    def find_settings(
        self, folders: pytest.TempPathFactory, case: SettingCase, minor: int
    ) -> list[VersionSetting]:
        root = folders.mktemp('project')
        ProjectBuilder(root=root).write(case.path, case.line.format(minor=minor))
        return list(find_version_settings(root))

    @given(case=stated, minor=minors, target=minors)
    def test_a_stated_version_is_behind_every_newer_target(
        self,
        *,
        tmp_path_factory: pytest.TempPathFactory,
        case: SettingCase,
        minor: int,
        target: int,
    ) -> None:
        (setting,) = self.find_settings(tmp_path_factory, case, minor)
        assert setting.is_behind(PythonVersion(text=f'3.{target}')) is (minor < target)

    @given(case=unrelated, minor=minors)
    def test_other_numbers_are_not_settings(
        self, *, tmp_path_factory: pytest.TempPathFactory, case: SettingCase, minor: int
    ) -> None:
        assert self.find_settings(tmp_path_factory, case, minor) == []

    def test_a_range_that_reaches_the_target_is_not_behind(self, tmp_path: Path) -> None:
        ProjectBuilder(root=tmp_path).write('pyproject.toml', 'requires-python = ">=3.12,<3.16"')
        (setting,) = find_version_settings(tmp_path)
        assert not setting.is_behind(PythonVersion(text='3.15'))
