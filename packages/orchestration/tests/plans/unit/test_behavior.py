from collections import Counter
from operator import attrgetter
from string import ascii_lowercase

import msgspec
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.core.exception import (
    CommandTimeoutError,
    UnrecordedCommandError,
    UnrunnableCommandError,
    UnstableCommandError,
)
from worker_orchestration.schemas.baseline import CommandOutput
from worker_orchestration.services.plans.behavior import BehaviorCheck, OutputDifference
from worker_orchestration.testing.commands import create_runner_with_script, create_steady_runner

commands = st.text(alphabet=f'{ascii_lowercase} -', min_size=1, max_size=12)
runnable_exit_codes = st.integers(0, 125) | st.integers(128, 255)
command_outputs = st.builds(
    CommandOutput,
    command=commands,
    exit_code=runnable_exit_codes,
    output=st.text(max_size=20),
)
output_lists = st.lists(command_outputs, max_size=5, unique_by=attrgetter('command'))

type Edit = tuple[str, int]

stdout_edits = st.tuples(st.text(min_size=1, max_size=3), st.just(0))
exit_code_edits = st.tuples(st.just(''), st.integers(1, 255))
changing_edits = stdout_edits | exit_code_edits
optional_edits = st.just(('', 0)) | changing_edits

QUIET_SUCCESS = CommandOutput(command='make', exit_code=0, output='')


def edit_output(output: CommandOutput, edit: Edit) -> CommandOutput:
    suffix, shift = edit
    exit_code = (output.exit_code + shift) % 256
    return msgspec.structs.replace(output, exit_code=exit_code, output=output.output + suffix)


def get_commands(outputs: list[CommandOutput]) -> list[str]:
    return [output.command for output in outputs]


def get_revision_command(revision: tuple[CommandOutput, Edit]) -> str:
    before, _ = revision
    return before.command


def insert_output(
    others: list[CommandOutput], output: CommandOutput, position: int
) -> list[CommandOutput]:
    kept = [other for other in others if other.command != output.command]
    return [*kept[:position], output, *kept[position:]]


class TestRecordOutputs:
    @given(outputs=output_lists)
    @example(outputs=[CommandOutput(command='make', exit_code=125, output='')]).via(
        'the code below the unrunnable ones'
    )
    @example(outputs=[CommandOutput(command='make', exit_code=128, output='')]).via(
        'the code above the unrunnable ones'
    )
    def test_unchanged_runner_gives_no_difference(self, *, outputs: list[CommandOutput]) -> None:
        check = BehaviorCheck(runner=create_steady_runner(outputs))
        names = get_commands(outputs)

        recorded = check.record_outputs(names)

        assert isinstance(recorded, list)
        assert Counter(recorded) == Counter(outputs)
        assert check.find_differences(names, outputs) == []

    @given(
        others=output_lists,
        output=command_outputs,
        exit_code=st.sampled_from([126, 127]),
        position=st.integers(0, 5),
    )
    def test_unrunnable_command_is_refused(
        self,
        *,
        others: list[CommandOutput],
        output: CommandOutput,
        exit_code: int,
        position: int,
    ) -> None:
        unrunnable = msgspec.structs.replace(output, exit_code=exit_code)
        outputs = insert_output(others, unrunnable, position)
        check = BehaviorCheck(runner=create_steady_runner(outputs))

        problem = check.record_outputs(get_commands(outputs))

        assert isinstance(problem, UnrunnableCommandError)
        assert problem.command == unrunnable.command
        assert problem.exit_code == exit_code

    @given(
        others=output_lists,
        output=command_outputs,
        edit=changing_edits,
        position=st.integers(0, 5),
    )
    @example(others=[], output=QUIET_SUCCESS, edit=('x', 0), position=0).via('only stdout differs')
    @example(others=[], output=QUIET_SUCCESS, edit=('', 1), position=0).via(
        'only the exit code differs'
    )
    def test_command_with_two_different_runs_is_refused(
        self,
        *,
        others: list[CommandOutput],
        output: CommandOutput,
        edit: Edit,
        position: int,
    ) -> None:
        outputs = insert_output(others, output, position)
        runner = create_runner_with_script(
            outputs, output.command, (output, edit_output(output, edit))
        )
        check = BehaviorCheck(runner=runner)

        problem = check.record_outputs(get_commands(outputs))

        assert isinstance(problem, UnstableCommandError)
        assert problem.command == output.command

    @given(
        others=output_lists,
        output=command_outputs,
        completed_runs=st.sampled_from([0, 1]),
        position=st.integers(0, 5),
    )
    def test_timeout_is_returned_as_it_is(
        self,
        *,
        others: list[CommandOutput],
        output: CommandOutput,
        completed_runs: int,
        position: int,
    ) -> None:
        timeout = CommandTimeoutError(command=output.command, seconds=1.0)
        outputs = insert_output(others, output, position)
        runner = create_runner_with_script(
            outputs, output.command, (*[output] * completed_runs, timeout)
        )
        check = BehaviorCheck(runner=runner)

        assert check.record_outputs(get_commands(outputs)) is timeout


class TestFindDifferences:
    @given(
        revisions=st.lists(
            st.tuples(command_outputs, optional_edits),
            max_size=6,
            unique_by=get_revision_command,
        )
    )
    @example(revisions=[(QUIET_SUCCESS, ('x', 0))]).via('only stdout changed')
    @example(revisions=[(QUIET_SUCCESS, ('', 1))]).via('only the exit code changed')
    def test_each_changed_command_gives_exactly_one_difference(
        self, *, revisions: list[tuple[CommandOutput, Edit]]
    ) -> None:
        recorded = [before for before, _ in revisions]
        current = [edit_output(before, edit) for before, edit in revisions]
        check = BehaviorCheck(runner=create_steady_runner(current))

        differences = check.find_differences(get_commands(recorded), recorded)

        assert isinstance(differences, list)
        assert Counter(differences) == Counter(
            OutputDifference(before=before, after=after)
            for before, after in zip(recorded, current, strict=True)
            if before != after
        )

    @given(others=output_lists, output=command_outputs, position=st.integers(0, 5))
    def test_unrecorded_command_is_refused_before_anything_runs(
        self, *, others: list[CommandOutput], output: CommandOutput, position: int
    ) -> None:
        outputs = insert_output(others, output, position)
        recorded = [other for other in outputs if other.command != output.command]
        runner = create_steady_runner(outputs)

        problem = BehaviorCheck(runner=runner).find_differences(get_commands(outputs), recorded)

        assert isinstance(problem, UnrecordedCommandError)
        assert problem.command == output.command
        assert runner.ran_commands == []

    @given(others=output_lists, output=command_outputs, position=st.integers(0, 5))
    def test_timeout_is_returned_as_it_is(
        self, *, others: list[CommandOutput], output: CommandOutput, position: int
    ) -> None:
        timeout = CommandTimeoutError(command=output.command, seconds=1.0)
        outputs = insert_output(others, output, position)
        runner = create_runner_with_script(outputs, output.command, (timeout,))
        check = BehaviorCheck(runner=runner)

        assert check.find_differences(get_commands(outputs), outputs) is timeout
