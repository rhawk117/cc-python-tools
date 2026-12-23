from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.services.toolchain import Toolchain, read_toolchain

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

type ProjectFiles = tuple[tuple[str, str], ...]

PYPROJECT_NAME = 'pyproject.toml'
MYPY_INI = 'mypy.ini'
NOTHING_CONFIGURED = Toolchain(
    uv=False,
    formatters=(),
    linters=(),
    type_checkers=(),
    test_runners=(),
)


@dataclass(slots=True, kw_only=True, frozen=True)
class ConfigFileCase:
    filename: str
    expected: Toolchain


def toml_array(names: tuple[str, ...]) -> str:
    listed = ', '.join(f'"{name}"' for name in names)
    return f'[{listed}]'


def chosen_by(chosen: dict[str, str], how: str) -> tuple[str, ...]:
    return tuple(tool for tool, way in chosen.items() if way == how)


def pyproject_text(chosen: dict[str, str]) -> str:
    lines = [
        '[project]',
        'name = "sample"',
        f'dependencies = {toml_array(chosen_by(chosen, "dependency"))}',
        '[project.optional-dependencies]',
        f'extra = {toml_array(chosen_by(chosen, "optional"))}',
        '[dependency-groups]',
        f'dev = {toml_array(chosen_by(chosen, "group"))}',
        *(f'[tool.{tool}]' for tool in chosen_by(chosen, 'table')),
    ]
    return '\n'.join(lines) + '\n'


def black_mypy_files(black: str, mypy: str) -> ProjectFiles:
    chosen = {'black': black, 'mypy': mypy}
    config = ((MYPY_INI, '[mypy]\n'),) if mypy == 'config' else ()
    return ((PYPROJECT_NAME, pyproject_text(chosen)), *config)


class TestReadToolchain:
    uv_setups = st.sampled_from((
        (('uv.lock', ''),),
        (('uv.toml', ''),),
        ((PYPROJECT_NAME, '[tool.uv]\n'),),
    ))
    black_setups = st.sampled_from(('dependency', 'optional', 'group', 'table'))
    mypy_setups = st.sampled_from(('config', 'table', 'dependency', 'optional', 'group'))
    config_file_cases = st.sampled_from((
        ConfigFileCase(
            filename='ruff.toml',
            expected=replace(NOTHING_CONFIGURED, formatters=('ruff',), linters=('ruff',)),
        ),
        ConfigFileCase(
            filename='.ruff.toml',
            expected=replace(NOTHING_CONFIGURED, formatters=('ruff',), linters=('ruff',)),
        ),
        ConfigFileCase(
            filename='ty.toml', expected=replace(NOTHING_CONFIGURED, type_checkers=('ty',))
        ),
        ConfigFileCase(
            filename='pytest.toml', expected=replace(NOTHING_CONFIGURED, test_runners=('pytest',))
        ),
        ConfigFileCase(
            filename='.pytest.toml', expected=replace(NOTHING_CONFIGURED, test_runners=('pytest',))
        ),
        ConfigFileCase(
            filename='pytest.ini', expected=replace(NOTHING_CONFIGURED, test_runners=('pytest',))
        ),
        ConfigFileCase(
            filename='.pytest.ini', expected=replace(NOTHING_CONFIGURED, test_runners=('pytest',))
        ),
        ConfigFileCase(
            filename='mypy.ini', expected=replace(NOTHING_CONFIGURED, type_checkers=('mypy',))
        ),
        ConfigFileCase(
            filename='.mypy.ini', expected=replace(NOTHING_CONFIGURED, type_checkers=('mypy',))
        ),
        ConfigFileCase(
            filename='pyrightconfig.json',
            expected=replace(NOTHING_CONFIGURED, type_checkers=('pyright',)),
        ),
        ConfigFileCase(
            filename='.flake8', expected=replace(NOTHING_CONFIGURED, linters=('flake8',))
        ),
        ConfigFileCase(
            filename='pylintrc', expected=replace(NOTHING_CONFIGURED, linters=('pylint',))
        ),
        ConfigFileCase(
            filename='.pylintrc', expected=replace(NOTHING_CONFIGURED, linters=('pylint',))
        ),
        ConfigFileCase(
            filename='pylintrc.toml', expected=replace(NOTHING_CONFIGURED, linters=('pylint',))
        ),
        ConfigFileCase(
            filename='.pylintrc.toml', expected=replace(NOTHING_CONFIGURED, linters=('pylint',))
        ),
        ConfigFileCase(
            filename='.style.yapf', expected=replace(NOTHING_CONFIGURED, formatters=('yapf',))
        ),
    ))

    def project_folder(self, factory: pytest.TempPathFactory, files: ProjectFiles) -> Path:
        folder = factory.mktemp('project')
        for name, text in files:
            folder.joinpath(name).write_text(text, encoding='utf-8')

        return folder

    @given(files=uv_setups)
    def test_uv_lock_or_uv_settings_mark_a_uv_project(
        self, tmp_path_factory: pytest.TempPathFactory, *, files: ProjectFiles
    ) -> None:
        folder = self.project_folder(tmp_path_factory, files)

        assert read_toolchain(folder).uv is True

    def test_poetry_project_is_not_a_uv_project(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        poetry = ((PYPROJECT_NAME, '[tool.poetry]\nname = "sample"\n'),)
        folder = self.project_folder(tmp_path_factory, poetry)

        assert read_toolchain(folder).uv is False

    def test_folder_without_a_project_file_reports_nothing(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        folder = self.project_folder(tmp_path_factory, ())

        assert read_toolchain(folder) == NOTHING_CONFIGURED

    def test_malformed_project_file_reports_nothing(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        folder = self.project_folder(tmp_path_factory, ((PYPROJECT_NAME, 'name = [\n'),))

        assert read_toolchain(folder) == NOTHING_CONFIGURED

    @given(black=black_setups, mypy=mypy_setups)
    def test_black_and_mypy_are_the_only_tools_reported(
        self, tmp_path_factory: pytest.TempPathFactory, *, black: str, mypy: str
    ) -> None:
        folder = self.project_folder(tmp_path_factory, black_mypy_files(black, mypy))
        black_and_mypy = Toolchain(
            uv=False,
            formatters=('black',),
            linters=(),
            type_checkers=('mypy',),
            test_runners=(),
        )

        assert read_toolchain(folder) == black_and_mypy

    @given(case=config_file_cases)
    def test_a_config_file_names_its_tool(
        self, tmp_path_factory: pytest.TempPathFactory, *, case: ConfigFileCase
    ) -> None:
        folder = self.project_folder(tmp_path_factory, ((case.filename, ''),))

        assert read_toolchain(folder) == case.expected

    def test_black_with_ruff_lint_settings_keeps_black_as_the_only_formatter(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        pyproject = '[project]\ndependencies = ["black"]\n[tool.ruff.lint]\nselect = ["E"]\n'
        folder = self.project_folder(tmp_path_factory, ((PYPROJECT_NAME, pyproject),))

        assert read_toolchain(folder).formatters == ('black',)

    def test_black_with_a_ruff_format_table_keeps_both_formatters(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        pyproject = (
            '[project]\ndependencies = ["black"]\n[tool.ruff.format]\nquote-style = "single"\n'
        )
        folder = self.project_folder(tmp_path_factory, ((PYPROJECT_NAME, pyproject),))

        first, second = read_toolchain(folder).formatters

        assert first == 'ruff'
        assert second == 'black'

    def test_black_with_a_ruff_toml_format_table_keeps_both_formatters(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        files = (
            (PYPROJECT_NAME, '[project]\ndependencies = ["black"]\n'),
            ('ruff.toml', '[format]\nquote-style = "single"\n'),
        )
        folder = self.project_folder(tmp_path_factory, files)

        first, second = read_toolchain(folder).formatters

        assert first == 'ruff'
        assert second == 'black'
