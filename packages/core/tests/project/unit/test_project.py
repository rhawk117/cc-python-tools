from dataclasses import dataclass
from string import ascii_letters

from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.core.exception import VersionRequiredError
from python_agent_tools_core.schemas.version import PythonVersion
from python_agent_tools_core.services.project import (
    PROJECT_ROOT_VARIABLE,
    floor_from_requires_python,
    read_pyproject,
    read_requires_python,
)


@dataclass(slots=True, kw_only=True, frozen=True)
class FloorCase:
    requires_python: str
    floor: str


class TestFloorFromRequiresPython:
    floor_cases = st.sampled_from((
        FloorCase(requires_python='>=3.12', floor='3.12'),
        FloorCase(requires_python='>=3.12,<4', floor='3.12'),
        FloorCase(requires_python='~=3.11', floor='3.11'),
        FloorCase(requires_python='==3.13.*', floor='3.13'),
        FloorCase(requires_python='==3.10.4', floor='3.10'),
        FloorCase(requires_python='>=3.9,>=3.12', floor='3.12'),
    ))
    clauses_without_lower_bound = st.builds(
        '{}3.{}'.format,
        st.sampled_from(('<', '<=', '!=', '>')),
        st.integers(min_value=0, max_value=99),
    )
    ranges_without_lower_bound = st.lists(clauses_without_lower_bound, max_size=3).map(','.join)

    @given(case=floor_cases)
    def test_the_lower_bound_is_the_floor(self, *, case: FloorCase) -> None:
        assert floor_from_requires_python(case.requires_python) == PythonVersion(text=case.floor)

    @given(requires_python=ranges_without_lower_bound)
    @example(requires_python='<4').via('upper-bound-only')
    @example(requires_python='!=3.12').via('exclusion-only')
    @example(requires_python='>3.11').via('exclusive-lower-bound')
    @example(requires_python='nonsense').via('not-a-range')
    @example(requires_python='>=4.0').via('no-python-3-floor')
    @example(requires_python='').via('empty')
    def test_a_range_without_a_usable_lower_bound_asks_for_version(
        self, *, requires_python: str
    ) -> None:
        assert isinstance(floor_from_requires_python(requires_python), VersionRequiredError)


class TestReadRequiresPython:
    documents_without_requires_python = st.one_of(
        st.builds('[project]\nname = "{}"\n'.format, st.text(alphabet=ascii_letters)),
        st.builds('[project]\nrequires-python = {}\n'.format, st.integers()),
        st.builds('project = {}\n'.format, st.integers()),
    )

    def test_the_project_table_supplies_requires_python(self) -> None:
        assert read_requires_python('[project]\nrequires-python = ">=3.12"\n') == '>=3.12'

    @given(pyproject=documents_without_requires_python)
    @example(pyproject='[project\n').via('malformed')
    @example(pyproject='').via('empty')
    @example(pyproject='[project]\nname = "x"\n').via('no-requires-python')
    @example(pyproject='project = 3\n').via('project-not-a-table')
    @example(pyproject='[project]\nrequires-python = 3\n').via('not-a-string')
    def test_anything_else_asks_for_version(self, *, pyproject: str) -> None:
        assert isinstance(read_requires_python(pyproject), VersionRequiredError)


class TestReadPyproject:
    def test_an_unset_project_directory_asks_for_version(self) -> None:
        assert isinstance(read_pyproject({}), VersionRequiredError)

    def test_an_empty_project_directory_asks_for_version(self) -> None:
        assert isinstance(read_pyproject({PROJECT_ROOT_VARIABLE: ''}), VersionRequiredError)

    def test_a_project_file_that_is_not_utf8_asks_for_version(
        self, undecodable_environment: dict[str, str]
    ) -> None:
        assert isinstance(read_pyproject(undecodable_environment), VersionRequiredError)
