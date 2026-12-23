import shlex
import time
from string import ascii_letters, digits
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.adapters.commands import ShellCommandRunner
from worker_orchestration.core.exception import CommandTimeoutError
from worker_orchestration.schemas.baseline import CommandOutput

if TYPE_CHECKING:
    from pathlib import Path

REPLACEMENT = chr(0xFFFD)


@pytest.fixture(scope='module')
def shell_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp('shell-root').resolve()


class TestRunCommand:
    printed_texts = st.text(alphabet=f'{ascii_letters}{digits} %$;"' + "'" + chr(10), max_size=20)

    def test_command_runs_at_the_root(self, shell_root: Path) -> None:
        output = ShellCommandRunner(root=shell_root).run_command('pwd -P')

        assert output == CommandOutput(
            command='pwd -P', exit_code=0, output=f'{shell_root}{chr(10)}'
        )

    @given(text=printed_texts, exit_code=st.integers(0, 255))
    @example(text='', exit_code=127).via('a code the check refuses still comes through')
    def test_stdout_and_exit_code_are_kept(
        self, shell_root: Path, *, text: str, exit_code: int
    ) -> None:
        command = f'printf %s {shlex.quote(text)}; exit {exit_code}'

        output = ShellCommandRunner(root=shell_root).run_command(command)

        assert output == CommandOutput(command=command, exit_code=exit_code, output=text)

    @given(printed=printed_texts, complaint=printed_texts.filter(bool))
    def test_stderr_is_left_out(self, shell_root: Path, *, printed: str, complaint: str) -> None:
        command = f'printf %s {shlex.quote(complaint)} >&2; printf %s {shlex.quote(printed)}'

        output = ShellCommandRunner(root=shell_root).run_command(command)

        assert output == CommandOutput(command=command, exit_code=0, output=printed)

    @given(head=printed_texts, tail=printed_texts)
    def test_output_that_is_not_utf8_survives(
        self, shell_root: Path, *, head: str, tail: str
    ) -> None:
        octal_escape = shlex.quote(f'%s{chr(92)}377%s')
        command = f'printf {octal_escape} {shlex.quote(head)} {shlex.quote(tail)}'

        output = ShellCommandRunner(root=shell_root).run_command(command)

        assert output == CommandOutput(
            command=command, exit_code=0, output=f'{head}{REPLACEMENT}{tail}'
        )

    def test_slow_command_times_out_without_waiting_for_the_background(
        self, shell_root: Path
    ) -> None:
        runner = ShellCommandRunner(root=shell_root, timeout_seconds=0.2)
        started = time.monotonic()

        problem = runner.run_command('sleep 4 & wait')

        elapsed = time.monotonic() - started
        assert isinstance(problem, CommandTimeoutError)
        assert problem.command == 'sleep 4 & wait'
        assert problem.seconds == 0.2
        assert elapsed < 3
