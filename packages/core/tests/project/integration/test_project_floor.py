from pathlib import Path
from string import ascii_lowercase

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.core.exception import VersionRequiredError
from python_agent_tools_core.schemas.version import PythonVersion
from python_agent_tools_core.services.project import PROJECT_ROOT_VARIABLE, resolve_floor


class TestResolveFloor:
    unusable_requires_python = st.one_of(
        st.integers().map(str),
        st.text(alphabet=ascii_lowercase, min_size=1).map('"{}"'.format),
    )

    @pytest.fixture
    def environment(self, tmp_path: Path) -> dict[str, str]:
        return {PROJECT_ROOT_VARIABLE: str(tmp_path)}

    def write_pyproject(self, environment: dict[str, str], text: str) -> None:
        root = environment[PROJECT_ROOT_VARIABLE]
        Path(root).joinpath('pyproject.toml').write_text(text, encoding='utf-8')

    def test_the_floor_comes_from_the_project_pyproject(self, environment: dict[str, str]) -> None:
        self.write_pyproject(environment, '[project]\nrequires-python = ">=3.12"\n')
        assert resolve_floor(environment) == PythonVersion(text='3.12')

    def test_a_missing_pyproject_asks_for_version(self, environment: dict[str, str]) -> None:
        assert isinstance(resolve_floor(environment), VersionRequiredError)

    def test_a_malformed_pyproject_asks_for_version(self, environment: dict[str, str]) -> None:
        self.write_pyproject(environment, '[project\n')
        assert isinstance(resolve_floor(environment), VersionRequiredError)

    def test_a_pyproject_without_requires_python_asks_for_version(
        self, environment: dict[str, str]
    ) -> None:
        self.write_pyproject(environment, '[project]\nname = "x"\n')
        assert isinstance(resolve_floor(environment), VersionRequiredError)

    def test_a_pyproject_that_is_not_utf8_asks_for_version(
        self, undecodable_environment: dict[str, str]
    ) -> None:
        assert isinstance(resolve_floor(undecodable_environment), VersionRequiredError)

    @given(requires_python=unusable_requires_python)
    @example(requires_python='3').via('not-a-string')
    @example(requires_python='"nonsense"').via('not-a-range')
    def test_an_unusable_requires_python_asks_for_version(
        self, tmp_path_factory: pytest.TempPathFactory, *, requires_python: str
    ) -> None:
        environment = {PROJECT_ROOT_VARIABLE: str(tmp_path_factory.mktemp('project'))}
        self.write_pyproject(environment, f'[project]\nrequires-python = {requires_python}\n')
        assert isinstance(resolve_floor(environment), VersionRequiredError)

    def test_an_unset_project_directory_asks_for_version(self) -> None:
        assert isinstance(resolve_floor({}), VersionRequiredError)
