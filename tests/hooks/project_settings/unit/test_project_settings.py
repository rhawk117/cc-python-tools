"""The project settings hook's comparison, its handler and the files it watches."""

import asyncio
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_hooks.payload import AskAnswer, HookHandler, HookInput
from python_agent_hooks.project_settings import ProjectSettingsHandler, SettingsPolicy
from python_agent_hooks.suppressions import TextChange

if TYPE_CHECKING:
    from pathlib import Path

    from python_agent_hooks.payload import HookAnswer

pytestmark = pytest.mark.unit

PROJECT = '[project]\nname = "demo"\ndescription = "first"\ndependencies = ["requests"]\n'
RUFF = '[lint]\nselect = ["E"]\n'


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


class TestProjectSettingsHandler:
    handler = ProjectSettingsHandler()

    def answer(self, hook_input: HookInput) -> HookAnswer | None:
        return asyncio.run(self.handler.handle(hook_input))

    def test_edit_that_changes_a_dependency_asks(self, tmp_path: Path) -> None:
        target = tmp_path / 'pyproject.toml'
        target.write_text(PROJECT, encoding='utf-8')
        hook_input = edit_input(path=str(target), old='"requests"', new='"httpx"')
        assert self.answer(hook_input) == AskAnswer(
            reason=expected_reason('pyproject.toml', 'project.dependencies'),
        )

    def test_edit_that_changes_the_description_does_not_ask(self, tmp_path: Path) -> None:
        target = tmp_path / 'pyproject.toml'
        target.write_text(PROJECT, encoding='utf-8')
        hook_input = edit_input(path=str(target), old='"first"', new='"second"')
        assert self.answer(hook_input) is None

    def test_write_of_a_new_ruff_file_asks(self, tmp_path: Path) -> None:
        hook_input = write_input(path=str(tmp_path / 'ruff.toml'), content=RUFF)
        assert self.answer(hook_input) == AskAnswer(
            reason=expected_reason('ruff.toml', 'lint.select'),
        )

    def test_write_of_an_unparseable_project_file_asks(self, tmp_path: Path) -> None:
        target = tmp_path / 'pyproject.toml'
        target.write_text(PROJECT, encoding='utf-8')
        hook_input = write_input(path=str(target), content='name = ')
        assert self.answer(hook_input) == AskAnswer(
            reason='pyproject.toml cannot be parsed as TOML before or after this change',
        )

    def test_unwatched_file_is_not_checked(self, tmp_path: Path) -> None:
        hook_input = write_input(path=str(tmp_path / 'README.md'), content=RUFF)
        assert self.answer(hook_input) is None

    def test_bash_input_is_not_checked(self, tmp_path: Path) -> None:
        hook_input = HookInput(tool_name='Bash', file_path=str(tmp_path / 'ruff.toml'))
        assert self.answer(hook_input) is None

    def test_handler_satisfies_the_hook_protocol(self) -> None:
        assert isinstance(self.handler, HookHandler)
