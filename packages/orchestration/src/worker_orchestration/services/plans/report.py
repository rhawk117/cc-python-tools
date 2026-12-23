"""Plain-text views of what the worker-plan checks found, for the orchestrator to read."""

from difflib import unified_diff
from itertools import chain
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from worker_orchestration.schemas.baseline import CommandOutput, Definition
    from worker_orchestration.schemas.plans import WorkSlice
    from worker_orchestration.services.plans.behavior import OutputDifference
    from worker_orchestration.services.plans.definitions import DefinitionPair, DefinitionReport
    from worker_orchestration.services.plans.graph import Waves
    from worker_orchestration.services.plans.scope import ScopeReport


def describe_slice(work_slice: WorkSlice) -> str:
    files = ', '.join(work_slice.files)
    return f'\t{work_slice.name}\t{work_slice.agent}\t{files}'


def describe_wave(wave_number: int, wave: Sequence[WorkSlice]) -> str:
    parallel_note = ', run in parallel' if len(wave) > 1 else ''
    heading = f'Wave {wave_number}: {len(wave)} slice(s){parallel_note}'
    return '\n'.join(chain([heading], map(describe_slice, wave)))


def describe_waves(waves: Waves) -> str:
    return '\n\n'.join(
        describe_wave(wave_number, wave) for wave_number, wave in enumerate(waves, 1)
    )


def describe_issues(issues: Iterable[Exception]) -> str:
    return '\n'.join(f'problem: {issue}' for issue in issues)


def describe_paths(heading: str, paths: Sequence[str]) -> str:
    listed = ''.join(f'\n\t{path}' for path in paths) or '\n\tnone'
    return f'{heading}:{listed}'


def describe_scope(scope_report: ScopeReport) -> str:
    owner = scope_report.slice_name or 'the plan'
    return '\n'.join([
        describe_paths(f'Changed in {owner}', scope_report.in_scope),
        describe_paths('Changed in other slices', scope_report.other_slices),
        describe_paths('Changed outside the plan', scope_report.unexpected),
    ])


def list_output_lines(command_output: CommandOutput) -> list[str]:
    exit_line = f'exit code {command_output.exit_code}\n'
    return [exit_line, *command_output.output.splitlines(keepends=True)]


def describe_difference(difference: OutputDifference) -> str:
    command = difference.before.command
    diff_lines = unified_diff(
        list_output_lines(difference.before),
        list_output_lines(difference.after),
        fromfile=f'recorded: {command}',
        tofile=f'now: {command}',
        lineterm='',
    )
    return '\n'.join(line.removesuffix('\n') for line in diff_lines)


def describe_behavior(commands: Sequence[str], differences: Sequence[OutputDifference]) -> str:
    changed_commands = {difference.before.command for difference in differences}
    unchanged_lines = (
        f'unchanged: {command}' for command in commands if command not in changed_commands
    )
    return '\n'.join(chain(unchanged_lines, map(describe_difference, differences)))


def describe_definition(definition: Definition) -> str:
    return f'{definition.path} {definition.name}'


def describe_pair(pair: DefinitionPair) -> str:
    return f'{describe_definition(pair.before)} -> {describe_definition(pair.after)}'


def describe_definitions(definition_report: DefinitionReport) -> str:
    return '\n'.join([
        describe_paths('Moved', list(map(describe_pair, definition_report.moved))),
        describe_paths('Changed', list(map(describe_pair, definition_report.changed))),
        describe_paths('Gone', list(map(describe_definition, definition_report.gone))),
        describe_paths('New', list(map(describe_definition, definition_report.new))),
        describe_paths('Unparsed', definition_report.unparsed),
    ])
