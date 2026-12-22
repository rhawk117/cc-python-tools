"""The suppression hook's comparison, its handler and the payload fields it reads."""

import asyncio
import json
import re
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_hooks.edits import TextChange
from python_agent_hooks.payload import (
    AskAnswer,
    ContextAnswer,
    HookHandler,
    HookInput,
    parse_hook_input,
)
from python_agent_hooks.suppressions import SuppressionHandler, SuppressionPolicy

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from python_agent_hooks.payload import HookAnswer

pytestmark = pytest.mark.unit

HASH = '#'
NOQA_LINE = f'value = 1  {HASH} noqa: F401'
TYPE_IGNORE_LINE = f'value = 1  {HASH} type: ignore[assignment]'


def expected_reason(*lines: str) -> str:
    listed = '\n'.join(lines)
    return f'This change adds lint or type suppressions:\n{listed}'


def edit_input(*, path: str, old: str, new: str) -> HookInput:
    return HookInput(tool_name='Edit', file_path=path, old_string=old, new_string=new)


def write_input(*, path: str, content: str) -> HookInput:
    return HookInput(tool_name='Write', file_path=path, content=content)


class TestSuppressionPolicy:
    def find_answer(self, before: str, after: str) -> AskAnswer | None:
        change = TextChange(before=before, after=after)
        return SuppressionPolicy(change=change).get_suppression_answer()

    def test_second_copy_of_a_suppression_is_reported(self) -> None:
        answer = self.find_answer(f'{NOQA_LINE}\n', f'{NOQA_LINE}\n{NOQA_LINE}\n')
        assert answer == AskAnswer(reason=expected_reason(NOQA_LINE))

    def test_mypy_ignore_errors_does_not_also_count_as_an_ignore(self) -> None:
        line = f'{HASH} mypy: ignore'
        answer = self.find_answer(f'{HASH} mypy: ignore-errors\n', f'{line}\n')
        assert answer == AskAnswer(reason=expected_reason(line))

    @given(text=st.text())
    def test_unchanged_text_is_never_reported(self, *, text: str) -> None:
        assert self.find_answer(text, text) is None

    @given(text=st.text())
    def test_removing_text_is_never_reported(self, *, text: str) -> None:
        assert self.find_answer(text, '') is None


class TestSuppressionComments:
    directives = st.one_of(
        st.sampled_from(('noqa', 'NoQA', 'noqa: F841', 'noqa: E741, F841')),
        st.sampled_from(('ruff: noqa', 'ruff:noqa: F401', 'flake8: noqa', 'flake8: noqa: E501')),
        st.sampled_from(('ruff: ignore[F401]', 'ruff:ignore[unused-import]')),
        st.sampled_from(('ruff: disable[E501, unused-import]', 'ruff: file-ignore[F401]')),
        st.sampled_from(('type: ignore', 'type: ignore[assignment]', 'type: ignore[ty:a, mypy:b]')),
        st.sampled_from(('ty: ignore', 'ty: ignore[invalid-argument-type]')),
        st.sampled_from(('pyright: ignore', 'pyright: ignore [reportPrivateUsage]')),
        st.sampled_from(('pyright: basic', 'pyright: strict, reportPrivateUsage=false')),
        st.sampled_from(('pyright: reportOptionalMemberAccess=none', 'mypy: ignore[attr-defined]')),
        st.sampled_from(('mypy: ignore-errors', 'mypy: disable-error-code="misc, no-redef"')),
        st.just('mypy: disallow-untyped-defs=False, disable-error-code=misc'),
        st.sampled_from(('pylint: disable=unused-import', 'pylint:disable = C0114, W0611')),
        st.sampled_from(('pylint: disable-next=all', 'pylint: skip-file')),
    )
    harmless_comments = st.one_of(
        st.sampled_from(('ruff, flake8, pylint, pyright, ty and mypy', 'remove the noqa later')),
        st.sampled_from(('ruff: the disable list lives in ruff.toml', 'ruff: enable[F401]')),
        st.sampled_from(('pylint: enable=unused-import', 'pylint: disable comments are reviewed')),
        st.sampled_from(('pyright: strict', 'pyright: reportPrivateUsage=true')),
        st.sampled_from(('pyright: basically strict', 'mypy: disallow-untyped-defs')),
        st.sampled_from(('mypy: this module passes', 'type checkers may ignore this')),
        st.sampled_from(('fmt: off', 'isort: skip')),
    )
    widened_lists = st.sampled_from((
        ('noqa: F401', 'noqa: F401, E501'),
        ('pylint: disable=unused-import', 'pylint: disable=unused-import, no-member'),
        ('pyright: reportA=false', 'pyright: reportA=false, reportB=none'),
        ('mypy: disable-error-code="misc"', 'mypy: disable-error-code="misc, no-redef"'),
        ('ruff: disable[F401]', 'ruff: disable[F401, E501]'),
    ))

    def create_line(self, comment: str) -> str:
        return f'value = 1  {HASH} {comment}'

    def find_answer(self, before: str, after: str) -> AskAnswer | None:
        change = TextChange(before=before, after=after)
        return SuppressionPolicy(change=change).get_suppression_answer()

    def test_other_edit_on_a_suppressed_line_is_not_reported(self) -> None:
        assert self.find_answer(NOQA_LINE, NOQA_LINE.replace('value', 'total')) is None

    def test_dropping_the_codes_is_reported(self) -> None:
        blanket = f'value = 1  {HASH} noqa'
        answer = self.find_answer(NOQA_LINE, blanket)
        assert answer == AskAnswer(reason=expected_reason(blanket))

    @given(directive=directives)
    def test_added_directive_is_reported_with_its_line(self, *, directive: str) -> None:
        line = self.create_line(directive)
        answer = self.find_answer('value = 1\n', f'{line}\n')
        assert answer == AskAnswer(reason=expected_reason(line))

    @given(directive=directives)
    def test_moved_directive_is_not_reported(self, *, directive: str) -> None:
        line = self.create_line(directive)
        assert self.find_answer(f'{line}\nother = 2\n', f'other = 2\n{line}\n') is None

    @given(directive=directives)
    def test_removed_directive_is_not_reported(self, *, directive: str) -> None:
        line = self.create_line(directive)
        assert self.find_answer(f'{line}\n', 'value = 1\n') is None

    @given(directive=directives)
    def test_respaced_directive_is_not_reported(self, *, directive: str) -> None:
        spaced = self.create_line(directive)
        tight = self.create_line(re.sub(r'(?<=[:,=]) | (?=[\[=])', '', directive))
        assert self.find_answer(spaced, tight) is None
        assert self.find_answer(tight, spaced) is None

    @given(comment=harmless_comments)
    def test_comment_that_suppresses_nothing_is_not_reported(self, *, comment: str) -> None:
        assert self.find_answer('value = 1\n', f'{self.create_line(comment)}\n') is None

    @given(names=widened_lists)
    def test_only_widening_a_code_list_is_reported(self, *, names: tuple[str, str]) -> None:
        narrow, wide = map(self.create_line, names)
        assert self.find_answer(narrow, wide) == AskAnswer(reason=expected_reason(wide))
        assert self.find_answer(wide, narrow) is None


class TestSuppressionHandler:
    handler = SuppressionHandler()

    def answer(self, hook_input: HookInput) -> HookAnswer | None:
        return asyncio.run(self.handler.handle(hook_input))

    def test_edit_that_adds_a_suppression_asks(self, tmp_path: Path) -> None:
        hook_input = edit_input(path=str(tmp_path / 'module.py'), old='value = 1', new=NOQA_LINE)
        assert self.answer(hook_input) == AskAnswer(reason=expected_reason(NOQA_LINE))

    def test_new_file_with_a_suppression_asks(self, tmp_path: Path) -> None:
        hook_input = write_input(path=str(tmp_path / 'new.py'), content=f'{TYPE_IGNORE_LINE}\n')
        assert self.answer(hook_input) == AskAnswer(reason=expected_reason(TYPE_IGNORE_LINE))

    def test_write_that_keeps_an_existing_suppression_is_not_reported(
        self,
        tmp_path: Path,
    ) -> None:
        target = tmp_path / 'module.py'
        target.write_text(f'{NOQA_LINE}\n', encoding='utf-8')
        hook_input = write_input(path=str(target), content=f'value = 2\n{NOQA_LINE}\n')
        assert self.answer(hook_input) is None

    def test_write_of_an_empty_file_is_not_reported(self, tmp_path: Path) -> None:
        hook_input = write_input(path=str(tmp_path / 'empty.py'), content='')
        assert self.answer(hook_input) is None

    def test_non_python_file_is_not_checked(self, tmp_path: Path) -> None:
        hook_input = write_input(path=str(tmp_path / 'notes.md'), content=f'{NOQA_LINE}\n')
        assert self.answer(hook_input) is None

    def test_bash_input_is_not_checked(self, tmp_path: Path) -> None:
        hook_input = HookInput(
            tool_name='Bash',
            file_path=str(tmp_path / 'module.py'),
            command=NOQA_LINE,
        )
        assert self.answer(hook_input) is None

    def test_handler_satisfies_the_hook_protocol(self) -> None:
        assert isinstance(self.handler, HookHandler)


class TestEditOfAFileOnDisk:
    handler = SuppressionHandler()

    def answer(self, hook_input: HookInput) -> HookAnswer | None:
        return asyncio.run(self.handler.handle(hook_input))

    def test_edit_without_the_hash_in_its_strings_asks(self, tmp_path: Path) -> None:
        target = tmp_path / 'module.py'
        target.write_text(f'value = 1  {HASH} TODO\n', encoding='utf-8')
        hook_input = edit_input(path=str(target), old='TODO', new='noqa: F401')
        assert self.answer(hook_input) == AskAnswer(reason=expected_reason(NOQA_LINE))

    def test_replace_all_reports_every_added_suppression(self, tmp_path: Path) -> None:
        target = tmp_path / 'module.py'
        target.write_text(f'value = 1  {HASH} TODO\n' * 2, encoding='utf-8')
        hook_input = HookInput(
            tool_name='Edit',
            file_path=str(target),
            old_string='TODO',
            new_string='noqa: F401',
            replace_all=True,
        )
        assert self.answer(hook_input) == AskAnswer(reason=expected_reason(NOQA_LINE, NOQA_LINE))

    def test_edit_whose_old_string_is_absent_compares_the_strings(self, tmp_path: Path) -> None:
        target = tmp_path / 'module.py'
        target.write_text('value = 1\n', encoding='utf-8')
        hook_input = edit_input(path=str(target), old='missing', new=NOQA_LINE)
        assert self.answer(hook_input) == AskAnswer(reason=expected_reason(NOQA_LINE))

    def test_edit_of_a_file_that_is_not_utf8_compares_the_strings(self, tmp_path: Path) -> None:
        target = tmp_path / 'module.py'
        target.write_bytes(b'\xff\n')
        hook_input = edit_input(path=str(target), old='value = 1', new=NOQA_LINE)
        assert self.answer(hook_input) == AskAnswer(reason=expected_reason(NOQA_LINE))

    def test_write_over_a_path_that_cannot_be_read_does_not_raise(self, tmp_path: Path) -> None:
        target = tmp_path / 'folder.py'
        target.mkdir()
        hook_input = write_input(path=str(target), content='value = 1\n')
        assert self.answer(hook_input) is None


class TestContextAnswer:
    def test_document_adds_context_without_a_permission_decision(self) -> None:
        answer = ContextAnswer(event='PreToolUse', additional_context='note')
        assert answer.document == {
            'hookSpecificOutput': {
                'hookEventName': 'PreToolUse',
                'additionalContext': 'note',
            },
        }


class TestParseHookInput:
    def parse(self, document: Mapping[str, object]) -> HookInput | None:
        return parse_hook_input(json.dumps(document).encode())

    def test_edit_fields_are_read(self) -> None:
        document = {
            'tool_name': 'Edit',
            'cwd': '/repo',
            'tool_input': {
                'file_path': '/repo/a.py',
                'old_string': 'a',
                'new_string': 'b',
                'replace_all': True,
            },
        }
        assert self.parse(document) == HookInput(
            tool_name='Edit',
            file_path='/repo/a.py',
            cwd='/repo',
            old_string='a',
            new_string='b',
            replace_all=True,
        )

    def test_write_content_is_read(self) -> None:
        document = {
            'tool_name': 'Write',
            'tool_input': {'file_path': '/repo/a.py', 'content': 'value = 1\n'},
        }
        assert self.parse(document) == HookInput(
            tool_name='Write',
            file_path='/repo/a.py',
            content='value = 1\n',
        )

    def test_bash_command_is_read(self) -> None:
        document = {'tool_name': 'Bash', 'tool_input': {'command': 'uv run pytest'}}
        assert self.parse(document) == HookInput(tool_name='Bash', command='uv run pytest')

    def test_missing_fields_default_to_empty(self) -> None:
        document = {'tool_name': 'Write', 'tool_input': {'file_path': '/repo/a.py'}}
        assert self.parse(document) == HookInput(tool_name='Write', file_path='/repo/a.py')

    def test_non_string_content_is_rejected(self) -> None:
        document = {'tool_name': 'Write', 'tool_input': {'file_path': 'a.py', 'content': 3}}
        assert self.parse(document) is None

    def test_non_boolean_replace_all_is_rejected(self) -> None:
        document = {'tool_name': 'Edit', 'tool_input': {'replace_all': 'yes'}}
        assert self.parse(document) is None
