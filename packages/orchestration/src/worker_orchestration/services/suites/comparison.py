"""Whether the suite ended up no worse and no heavier than it started.

Worse means a failing suite, a locked test that is gone or edited, or a planted fault that
the suite used to catch and now misses. Heavier means more lines than before plus the
growth the user approved, or a run slower by more than the slack: a tenth of the old time,
and never less than five seconds, which covers timing noise and a few new properties.
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from worker_orchestration.schemas.upgrade import (
        MeasuredSuite,
        ModuleMeasure,
        SuiteWeight,
        UpgradeState,
    )
    from worker_orchestration.services.suites.suite_run import SuiteRun
    from worker_orchestration.services.suites.worth import NamedTest


def describe_caught(measure: ModuleMeasure) -> str:
    if measure.problem:
        return 'not measured'

    return f'{len(measure.caught)} of {measure.summary.mutants}'


@dataclass(slots=True, kw_only=True, frozen=True)
class WeightSlack:
    time_ratio: float = 0.1
    min_seconds: float = 5.0

    def limit_seconds(self, before: float) -> float:
        return before + max(self.min_seconds, before * self.time_ratio)


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteAfter:
    run: SuiteRun
    weight: SuiteWeight
    digests: Mapping[NamedTest, str]
    measured: MeasuredSuite


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteComparison:
    state: UpgradeState
    before: MeasuredSuite
    after: SuiteAfter
    slack: WeightSlack = field(default_factory=WeightSlack)

    @property
    def line_limit(self) -> int:
        return self.state.before.lines + self.state.allowed_lines

    def find_failures(self) -> Iterator[str]:
        yield from (f'fails: {test}' for test in sorted(self.after.run.failed))

    def find_broken_locks(self) -> Iterator[str]:
        digests = {(test.path, test.name): digest for test, digest in self.after.digests.items()}
        for locked in self.state.locked:
            digest = digests.get((locked.path, locked.name))
            if digest is None:
                yield f'regression test gone: {locked.path} {locked.name} ({locked.reason})'

            if digest not in {None, locked.digest}:
                yield f'regression test edited: {locked.path} {locked.name} ({locked.reason})'

    def count_kept_locks(self) -> int:
        return len(self.state.locked) - len(list(self.find_broken_locks()))

    def find_lost_faults(self) -> Iterator[str]:
        for module, measure in self.after.measured.modules.items():
            earlier = self.before.modules.get(module)
            if earlier is None or earlier.problem:
                continue

            if measure.problem:
                yield f'can no longer be measured: {module}, {measure.problem}'

            lost = earlier.caught.intersection(measure.summary.survivors)
            yield from (f'no longer caught: {module} {label}' for label in sorted(lost))

    def find_extra_weight(self) -> Iterator[str]:
        weight = self.after.weight
        if weight.lines > self.line_limit:
            yield f'heavier: {weight.lines} lines of tests, over the limit of {self.line_limit}'

        limit = self.slack.limit_seconds(self.state.before.seconds)
        if weight.seconds > limit:
            yield f'slower: {weight.seconds:.1f} s, over the limit of {limit:.1f} s'

    def list_problems(self) -> list[str]:
        return [
            *self.find_failures(),
            *self.find_broken_locks(),
            *self.find_lost_faults(),
            *self.find_extra_weight(),
        ]

    def describe_modules(self) -> Iterator[str]:
        for module, measure in sorted(self.after.measured.modules.items()):
            earlier = self.before.modules.get(module)
            old_count = 'not measured' if earlier is None else describe_caught(earlier)
            yield f'| faults caught in {module} | {old_count} | {describe_caught(measure)} |'

    def render_markdown(self) -> str:
        before, weight = self.state.before, self.after.weight
        problems = self.list_problems()
        lines = [
            '| | before | after |',
            '| --- | --- | --- |',
            f'| lines of tests | {before.lines} | {weight.lines} (limit {self.line_limit}) |',
            f'| seconds | {before.seconds:.1f} | {weight.seconds:.1f} |',
            f'| regression tests | {len(self.state.locked)} | {self.count_kept_locks()} kept |',
            *self.describe_modules(),
            '',
        ]
        if not problems:
            return '\n'.join([*lines, 'No worse and no heavier.'])

        return '\n'.join([*lines, 'Worse than before:', *(f'- {item}' for item in problems)])
