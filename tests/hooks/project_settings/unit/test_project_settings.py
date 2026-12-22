"""The project settings hook's comparison, its handler and the files it watches."""

import asyncio
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_hooks.edits import TextChange
from python_agent_hooks.payload import AskAnswer, HookHandler, HookInput
from python_agent_hooks.project_settings import ProjectSettingsHandler, SettingsPolicy

if TYPE_CHECKING:
    from pathlib import Path

    from python_agent_hooks.payload import HookAnswer

pytestmark = pytest.mark.unit

PROJECT = '[project]\nname = "demo"\ndescription = "first"\ndependencies = ["requests"]\n'
RUFF = '[lint]\nselect = ["E"]\n'
TOML_NAMES = ('uv.toml', 'ruff.toml', '.ruff.toml', 'ty.toml', 'pytest.toml', '.pytest.toml')
INI_NAMES = ('pytest.ini', '.pytest.ini')
INI = '[pytest]\naddopts = -q\ntestpaths =\n    tests\n    more\n'


def expected_reason(name: str, *keys: str) -> str:
    listed = '\n'.join(keys)
    return f'This change alters the settings in {name}:\n{listed}'


def settings_issue(name: str, before: str, after: str) -> str | None:
    change = TextChange(before=before, after=after)
    return SettingsPolicy(name=name, change=change).get_settings_issue()


def edit_input(*, path: str, old: str, new: str) -> HookInput:
    return HookInput(tool_name='Edit', file_path=path, old_string=old, new_string=new)


def write_input(*, path: str, content: str) -> HookInput:
    return HookInput(tool_name='Write', file_path=path, content=content)


class TestSettingsPolicy:
    def test_dependency_change_names_the_key(self) -> None:
        after = PROJECT.replace('"requests"', '"httpx"')
        assert settings_issue('pyproject.toml', PROJECT, after) == expected_reason(
            'pyproject.toml',
            'project.dependencies',
        )

    def test_tool_setting_change_names_the_key(self) -> None:
        before = '[tool.ruff]\nline-length = 88\n'
        after = '[tool.ruff]\nline-length = 100\n'
        assert settings_issue('pyproject.toml', before, after) == expected_reason(
            'pyproject.toml',
            'tool.ruff.line-length',
        )

    def test_whole_settings_file_change_names_the_key(self) -> None:
        after = RUFF.replace('"E"', '"F"')
        assert settings_issue('ruff.toml', RUFF, after) == expected_reason(
            'ruff.toml', 'lint.select'
        )

    def test_comment_is_not_a_change(self) -> None:
        after = f'{PROJECT}# a note\n'
        assert settings_issue('pyproject.toml', PROJECT, after) is None

    def test_unwatched_table_is_not_a_change(self) -> None:
        after = PROJECT.replace('"demo"', '"other"')
        assert settings_issue('pyproject.toml', PROJECT, after) is None

    @given(description=st.text(alphabet=st.characters(categories=('Ll', 'Lu', 'Nd')), max_size=30))
    def test_any_description_is_not_a_change(self, *, description: str) -> None:
        after = PROJECT.replace('"first"', f'"{description}"')
        assert settings_issue('pyproject.toml', PROJECT, after) is None

    def test_unparseable_after_asks(self) -> None:
        assert settings_issue('pyproject.toml', PROJECT, 'name = ') == (
            'pyproject.toml cannot be parsed as TOML before or after this change'
        )

    def test_unparseable_before_asks(self) -> None:
        assert settings_issue('ruff.toml', 'select = [', RUFF) == (
            'ruff.toml cannot be parsed as TOML before or after this change'
        )


def answer(hook_input: HookInput) -> HookAnswer | None:
    return asyncio.run(ProjectSettingsHandler().handle(hook_input))


class TestEveryRecognizedSettingsFile:
    words = st.text(alphabet='abcdefgh', min_size=1, max_size=8)
    toml_names = st.sampled_from(TOML_NAMES)
    ini_names = st.sampled_from(INI_NAMES)

    @given(name=toml_names, value=words)
    def test_new_toml_setting_names_the_key(self, *, name: str, value: str) -> None:
        hook_input = write_input(path=f'/absent/{name}', content=f'[table]\nkey = "{value}"\n')
        assert answer(hook_input) == AskAnswer(reason=expected_reason(name, 'table.key'))

    @given(name=ini_names, value=words)
    def test_new_ini_setting_names_the_key(self, *, name: str, value: str) -> None:
        hook_input = write_input(path=f'/absent/{name}', content=f'[pytest]\nkey = {value}\n')
        assert answer(hook_input) == AskAnswer(reason=expected_reason(name, 'pytest.key'))

    @given(name=ini_names, value=words)
    def test_changed_ini_value_names_the_key(self, *, name: str, value: str) -> None:
        after = INI.replace('-q', f'-q --{value}')
        assert settings_issue(name, INI, after) == expected_reason(name, 'pytest.addopts')

    @given(name=ini_names, note=words)
    def test_ini_comment_and_layout_are_not_a_change(self, *, name: str, note: str) -> None:
        after = f'# {note}\n[pytest]\ntestpaths = tests\n\n    ; {note}\n    more\naddopts: -q\n'
        assert settings_issue(name, INI, after) is None

    @given(name=toml_names, note=words)
    def test_toml_comment_and_layout_are_not_a_change(self, *, name: str, note: str) -> None:
        after = f'# {note}\n\n[lint]\nselect=[\n    "E",\n]\n'
        assert settings_issue(name, RUFF, after) is None

    @given(name=ini_names)
    def test_changed_ini_key_case_names_both_keys(self, *, name: str) -> None:
        after = INI.replace('addopts', 'AddOpts')
        assert settings_issue(name, INI, after) == expected_reason(
            name, 'pytest.AddOpts', 'pytest.addopts'
        )

    @given(name=ini_names, value=words)
    def test_default_ini_section_is_an_ordinary_section(self, *, name: str, value: str) -> None:
        after = f'{INI}[DEFAULT]\nkey = {value}\n'
        assert settings_issue(name, INI, after) == expected_reason(name, 'DEFAULT.key')

    @given(name=ini_names)
    def test_unparseable_ini_asks_as_ini(self, *, name: str) -> None:
        assert settings_issue(name, INI, 'addopts = -q\n') == (
            f'{name} cannot be parsed as INI before or after this change'
        )


class TestProjectSettingsHandler:
    def test_edit_that_changes_a_dependency_asks(self, tmp_path: Path) -> None:
        target = tmp_path / 'pyproject.toml'
        target.write_text(PROJECT, encoding='utf-8')
        hook_input = edit_input(path=str(target), old='"requests"', new='"httpx"')
        assert answer(hook_input) == AskAnswer(
            reason=expected_reason('pyproject.toml', 'project.dependencies'),
        )

    def test_edit_that_changes_the_description_does_not_ask(self, tmp_path: Path) -> None:
        target = tmp_path / 'pyproject.toml'
        target.write_text(PROJECT, encoding='utf-8')
        hook_input = edit_input(path=str(target), old='"first"', new='"second"')
        assert answer(hook_input) is None

    def test_write_of_a_new_ruff_file_asks(self, tmp_path: Path) -> None:
        hook_input = write_input(path=str(tmp_path / 'ruff.toml'), content=RUFF)
        assert answer(hook_input) == AskAnswer(
            reason=expected_reason('ruff.toml', 'lint.select'),
        )

    def test_write_of_an_unparseable_project_file_asks(self, tmp_path: Path) -> None:
        target = tmp_path / 'pyproject.toml'
        target.write_text(PROJECT, encoding='utf-8')
        hook_input = write_input(path=str(target), content='name = ')
        assert answer(hook_input) == AskAnswer(
            reason='pyproject.toml cannot be parsed as TOML before or after this change',
        )

    def test_unwatched_file_is_not_checked(self, tmp_path: Path) -> None:
        hook_input = write_input(path=str(tmp_path / 'README.md'), content=RUFF)
        assert answer(hook_input) is None

    def test_bash_input_is_not_checked(self, tmp_path: Path) -> None:
        hook_input = HookInput(tool_name='Bash', file_path=str(tmp_path / 'ruff.toml'))
        assert answer(hook_input) is None

    def test_handler_satisfies_the_hook_protocol(self) -> None:
        assert isinstance(ProjectSettingsHandler(), HookHandler)


class TestFragmentsAndUnreadableFiles:
    def test_edit_with_absent_old_string_stays_silent(self, tmp_path: Path) -> None:
        target = tmp_path / 'pyproject.toml'
        target.write_text(PROJECT, encoding='utf-8')
        hook_input = edit_input(path=str(target), old='"absent"', new='[tool.ruff')
        assert answer(hook_input) is None

    def test_edit_of_a_missing_file_stays_silent(self, tmp_path: Path) -> None:
        hook_input = edit_input(path=str(tmp_path / 'ruff.toml'), old='"E"', new='"F"')
        assert answer(hook_input) is None

    def test_edit_with_an_unparseable_result_asks(self, tmp_path: Path) -> None:
        target = tmp_path / 'ruff.toml'
        target.write_text(RUFF, encoding='utf-8')
        hook_input = edit_input(path=str(target), old='["E"]', new='[')
        assert answer(hook_input) == AskAnswer(
            reason='ruff.toml cannot be parsed as TOML before or after this change',
        )

    def test_edit_of_an_unparseable_file_asks(self, tmp_path: Path) -> None:
        target = tmp_path / 'ruff.toml'
        target.write_text('select = [', encoding='utf-8')
        hook_input = edit_input(path=str(target), old='select', new='ignore')
        assert answer(hook_input) == AskAnswer(
            reason='ruff.toml cannot be parsed as TOML before or after this change',
        )

    def test_write_over_a_file_that_is_not_utf8_asks(self, tmp_path: Path) -> None:
        target = tmp_path / 'ruff.toml'
        target.write_bytes(b'\xff')
        hook_input = write_input(path=str(target), content='')
        assert answer(hook_input) == AskAnswer(
            reason='ruff.toml cannot be parsed as TOML before or after this change',
        )
