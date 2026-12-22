from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.toolchain import Toolchain, read_toolchain

if TYPE_CHECKING:
    from pathlib import Path

    from pytest import TempPathFactory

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


def pyproject_text(dependencies: tuple[str, ...], tables: tuple[str, ...]) -> str:
    listed = ', '.join(f'"{name}"' for name in dependencies)
    lines = ['[project]', 'name = "sample"', f'dependencies = [{listed}]', *tables]
    return '\n'.join(lines) + '\n'


def black_mypy_files(black: str, mypy: str) -> ProjectFiles:
    chosen = {'black': black, 'mypy': mypy}
    dependencies = tuple(tool for tool, how in chosen.items() if how == 'dependency')
    tables = tuple(f'[tool.{tool}]' for tool, how in chosen.items() if how == 'table')
    config = ((MYPY_INI, '[mypy]\n'),) if mypy == 'config' else ()
    return ((PYPROJECT_NAME, pyproject_text(dependencies, tables)), *config)


class TestReadToolchain:
    uv_setups = st.sampled_from((
        (('uv.lock', ''),),
        (('uv.toml', ''),),
        ((PYPROJECT_NAME, '[tool.uv]\n'),),
    ))
    black_setups = st.sampled_from(('dependency', 'table'))
    mypy_setups = st.sampled_from(('config', 'table', 'dependency'))

    def project_folder(self, factory: TempPathFactory, files: ProjectFiles) -> Path:
        folder = factory.mktemp('project')
        for name, text in files:
            (folder / name).write_text(text, encoding='utf-8')
        return folder

    @given(files=uv_setups)
    def test_uv_lock_or_uv_settings_mark_a_uv_project(
        self, tmp_path_factory: TempPathFactory, *, files: ProjectFiles
    ) -> None:
        folder = self.project_folder(tmp_path_factory, files)

        assert read_toolchain(folder).uv is True

    def test_poetry_project_is_not_a_uv_project(self, tmp_path_factory: TempPathFactory) -> None:
        poetry = ((PYPROJECT_NAME, '[tool.poetry]\nname = "sample"\n'),)
        folder = self.project_folder(tmp_path_factory, poetry)

        assert read_toolchain(folder).uv is False

    def test_folder_without_a_project_file_reports_nothing(
        self, tmp_path_factory: TempPathFactory
    ) -> None:
        folder = self.project_folder(tmp_path_factory, ())

        assert read_toolchain(folder) == NOTHING_CONFIGURED

    def test_malformed_project_file_reports_nothing(
        self, tmp_path_factory: TempPathFactory
    ) -> None:
        folder = self.project_folder(tmp_path_factory, ((PYPROJECT_NAME, 'name = [\n'),))

        assert read_toolchain(folder) == NOTHING_CONFIGURED

    @given(black=black_setups, mypy=mypy_setups)
    def test_black_and_mypy_are_the_only_tools_reported(
        self, tmp_path_factory: TempPathFactory, *, black: str, mypy: str
    ) -> None:
        folder = self.project_folder(tmp_path_factory, black_mypy_files(black, mypy))
        toolchain = read_toolchain(folder)

        assert toolchain.formatters == ('black',)
        assert toolchain.type_checkers == ('mypy',)
        assert toolchain.linters == ()
        assert toolchain.test_runners == ()
