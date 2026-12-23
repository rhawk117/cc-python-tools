"""The Bash hook's dependency ask and bare-python note, and how a command is split."""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_hooks.schemas.payload import AskAnswer, ContextAnswer, HookInput
from python_agent_hooks.services.shell_commands import ShellHandler
from python_agent_hooks.services.shell_parsing import parse_shell_commands

if TYPE_CHECKING:
    from python_agent_hooks.schemas.payload import HookAnswer

UV_PYPROJECT = '[project]\nname = "app"\n\n[tool.uv]\n'
PLAIN_PYPROJECT = '[project]\nname = "app"\n'
NO_PROJECT = Path('/nonexistent-project-for-shell-hook')


def bash_input(command: str) -> HookInput:
    return HookInput(tool_name='Bash', command=command)


def answer_in(project: Path, command: str) -> HookAnswer | None:
    return asyncio.run(ShellHandler(project_dir=project).handle(bash_input(command)))


def write_project(folder: Path, pyproject: str) -> Path:
    folder.joinpath('pyproject.toml').write_text(pyproject, encoding='utf-8')
    return folder


@pytest.fixture(scope='session')
def uv_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_project(tmp_path_factory.mktemp('uv-project'), UV_PYPROJECT)


@dataclass(slots=True, kw_only=True, frozen=True)
class SplitCase:
    command: str
    commands: tuple[tuple[str, ...], ...]


class TestDependencyAsk:
    asking_commands = st.sampled_from((
        'uv add httpx',
        'uv remove httpx',
        'cd app && uv add httpx',
        'echo start; uv remove httpx | tee log',
        'uv --directory app add httpx',
        'uv --project=app remove httpx',
        'uv -q add httpx',
        'FOO=1 uv add httpx',
        'sh -c "uv remove httpx"',
        'echo $(uv add httpx)',
        'uv sync\nuv add httpx',
        'uv \\\nadd httpx',
        "# don't pin it\nuv add httpx",
        "cat <<'EOF' > notes\nit's done\nEOF\nuv add httpx",
        'if true; then uv add httpx; fi',
        'timeout 60 uv add httpx',
        'sudo -u dev uv remove httpx',
        "bash -lc 'uv add httpx'",
        '~/.local/bin/uv add httpx',
        'echo "$(uv add foo)"',
        'x="$(uv add foo)"',
        'echo "`uv add foo`"',
        'echo "$(echo "$(uv add foo)")"',
        'echo "`echo \\`uv add foo\\``"',
        'echo "$(echo ")"; uv add foo)"',
        'echo "$( (cd app) && uv add foo )"',
        'sh -c \'echo "$(uv add foo)"\'',
        'eval "uv add foo"',
        "eval 'uv remove foo'",
        'echo foo | xargs uv add',
        'xargs -n 1 uv add',
        'find . -name x -exec uv add {} \\;',
        'find . -execdir uv add {} +',
        'find . -ok uv remove {} \\;',
        'find . -okdir uv remove {} \\;',
        'xargs -I {} -P 4 -d , uv add {}',
        'uv 2>/dev/null add foo',
    ))
    quiet_commands = st.sampled_from((
        'uv run python -c 1',
        'uv lock',
        'uv sync --frozen',
        'uv pip install httpx',
        'echo "uv add httpx"',
        "grep 'uv remove' notes.md",
        "echo '$(uv add foo)'",
        'echo ";" uv add foo',
        'git commit -m "use python && uv add"',
        "git commit -m \"$(cat <<'EOF'\nuv add it's done\nEOF\n)\"",
        'cat uv-add.txt',
        "cat <<'EOF' > setup.sh\nuv add httpx\nEOF",
        'ls # then; uv add httpx',
    ))

    @given(command=asking_commands)
    def test_dependency_command_is_asked_about(self, *, command: str) -> None:
        assert isinstance(answer_in(NO_PROJECT, command), AskAnswer)

    @given(command=quiet_commands)
    def test_other_uv_and_quoted_commands_are_not_asked_about(self, *, command: str) -> None:
        assert answer_in(NO_PROJECT, command) is None

    def test_ask_outranks_the_python_note(self, uv_project: Path) -> None:
        assert isinstance(answer_in(uv_project, 'python x.py && uv add httpx'), AskAnswer)


class TestBarePythonNote:
    noted_commands = st.sampled_from((
        'python x.py',
        'python3 -m pytest',
        'python3.14 -V',
        'FOO=1 python3 x',
        'cd src && python x.py | tee out',
        'ls; python2 a.py',
        '(python3 a)',
        'echo $(python3 -V)',
        'sudo python x.py',
        '"python3" x',
        'python3.14t -c 1',
        'echo `python -V`',
        'diff <(python a) b',
        'if python3 -c 1; then echo ok; fi',
        "python3 - <<'EOF'\nprint(1)\nEOF",
        'env python x',
        'bash -c "python3 -V"',
        'echo "$(python3 -V)"',
        'echo "`python3 -V`"',
        'echo "$(echo "$(python3 -V)")"',
        'echo `echo \\`python3 -V\\``',
        'eval "python3 -V"',
        'xargs python3',
        "find . -name '*.py' -exec python3 {} \\;",
    ))
    quiet_commands = st.sampled_from((
        'uv run python x.py',
        'echo python',
        'echo "python3 x"',
        'which python3',
        '/usr/bin/python3 -V',
        '.venv/bin/python -m pytest',
        "grep 'python' notes.md",
        'python-config --prefix',
        'xargs grep python',
        'find . -name python',
        'eval "echo python"',
        "echo '$(python3 -V)'",
        "echo '`python3 -V`'",
        'echo ";" python',
        'echo \\; python',
        'echo "a; python x"',
        'echo "\\$(python3 -V)"',
        'git commit -m "use python && uv add"',
        'cat python.md',
        'command -v python3',
        "cat <<'EOF' > f\npython x\nEOF",
        'ls # then; python x',
        '$PYTHON x.py',
        '',
    ))

    @pytest.fixture
    def plain_project(self, tmp_path: Path) -> Path:
        return write_project(tmp_path, PLAIN_PYPROJECT)

    @pytest.mark.regression
    @example(command='python x.py').via('regression: bare python in a uv project')
    @given(command=noted_commands)
    def test_bare_python_gets_the_uv_run_note(self, *, command: str, uv_project: Path) -> None:
        answer = answer_in(uv_project, command)
        assert isinstance(answer, ContextAnswer)
        assert answer.event == 'PreToolUse'

    @given(command=quiet_commands)
    def test_python_mentions_and_uv_run_get_no_note(
        self, *, command: str, uv_project: Path
    ) -> None:
        assert answer_in(uv_project, command) is None

    def test_note_names_uv_run_python(self, uv_project: Path) -> None:
        answer = answer_in(uv_project, 'python x.py')
        assert isinstance(answer, ContextAnswer)
        assert 'uv run python' in answer.additional_context

    def test_bare_python_outside_a_uv_project_gets_no_note(self, plain_project: Path) -> None:
        assert answer_in(plain_project, 'python x.py') is None

    def test_only_a_bash_call_is_answered(self, uv_project: Path) -> None:
        write_input = HookInput(tool_name='Write', command='uv add httpx')
        assert asyncio.run(ShellHandler(project_dir=uv_project).handle(write_input)) is None


class TestCommandSplitting:
    split_cases = st.sampled_from((
        SplitCase(
            command='cd app && uv add httpx | tee log',
            commands=(('cd', 'app'), ('uv', 'add', 'httpx'), ('tee', 'log')),
        ),
        SplitCase(command="python3 - <<'EOF'", commands=(('python3', '-'),)),
        SplitCase(command='echo "a;b" d#e #c', commands=(('echo', 'a;b', 'd#e'),)),
        SplitCase(command='python x 2>&1 > out', commands=(('python', 'x'),)),
        SplitCase(command='echo a 1>> log 0< in', commands=(('echo', 'a'),)),
        SplitCase(command='head -n 2 > out', commands=(('head', '-n', '2'),)),
        SplitCase(command='echo 2 > out', commands=(('echo', '2'),)),
        SplitCase(command='echo ";" "|" python', commands=(('echo', ';', '|', 'python'),)),
        SplitCase(command='echo "a $(b c) d"', commands=(('echo', 'a $ d'), ('b', 'c'))),
    ))
    unclosed_substitutions = st.sampled_from(('echo "$(python x"', 'echo `python x'))

    @given(case=split_cases)
    def test_command_splits_into_simple_commands(self, *, case: SplitCase) -> None:
        assert parse_shell_commands(case.command) == case.commands

    def test_unsplittable_command_gets_no_answer(self, uv_project: Path) -> None:
        assert answer_in(uv_project, 'echo "unterminated python') is None

    @given(command=unclosed_substitutions)
    def test_unclosed_substitution_gets_no_answer(self, *, command: str, uv_project: Path) -> None:
        assert answer_in(uv_project, command) is None

    @given(command=st.text())
    def test_any_text_splits_without_error(self, *, command: str) -> None:
        commands = parse_shell_commands(command)
        assert {words for words in commands if not words} == set()
