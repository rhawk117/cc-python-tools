"""Plain-text views of a plan check and a scope check for the orchestrator to read."""

from itertools import chain
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from worker_orchestration.schemas.plans import WorkSlice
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
