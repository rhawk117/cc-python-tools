"""Plants faults in source modules and records which ones their tests catch.

Every module is measured in one scratch worktree, so the working tree is never written. A
large module is sampled evenly over its whole length, and the same limit picks the same
faults again as long as the source is unchanged, which makes two measurements comparable.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from test_harness.adapters.runner import PytestRunner
from test_harness.services.value.campaign import MutationCampaign
from test_harness.services.value.report import CampaignReport

from worker_orchestration.schemas.upgrade import ModuleMeasure

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from test_harness.schemas.config import MutationSettings

    from worker_orchestration.schemas.upgrade import MeasuredSuite


def spread_evenly[T](items: Sequence[T], limit: int) -> list[T]:
    if len(items) <= limit:
        return list(items)

    return [items[index * len(items) // limit] for index in range(limit)]


@dataclass(slots=True, kw_only=True, frozen=True)
class ModuleMeasurer:
    root: Path
    project_folder: Path
    settings: MutationSettings
    max_mutants: int

    def measure_module(self, module: str, tests: Sequence[str]) -> ModuleMeasure:
        campaign = MutationCampaign(
            runner=PytestRunner(root=self.project_folder, settings=self.settings),
            target=self.root.joinpath(module),
            tests=tuple(str(self.root.joinpath(test)) for test in tests),
        )
        baseline = campaign.run_baseline()
        if problem := baseline.get_baseline_problem(self.settings):
            return ModuleMeasure(
                tests=tuple(tests),
                max_mutants=self.max_mutants,
                summary=CampaignReport(results=(), tests=frozenset()).summarize(),
                complete=False,
                problem=str(problem),
            )

        mutants = list(campaign.iter_mutants(None))
        results = list(campaign.iter_results(spread_evenly(mutants, self.max_mutants)))
        return ModuleMeasure(
            tests=tuple(tests),
            max_mutants=self.max_mutants,
            summary=CampaignReport(results=results, tests=baseline.passed).summarize(),
            complete=len(mutants) <= self.max_mutants,
        )


def describe_missed(measured: MeasuredSuite) -> list[str]:
    return [
        f'- {module} {label}'
        for module, measure in sorted(measured.modules.items())
        for label in measure.summary.survivors
    ]


def describe_measure(module: str, measure: ModuleMeasure) -> str:
    if measure.problem:
        return f'{module}: not measured, {measure.problem}'

    sampled = '' if measure.complete else ' (a sample)'
    return f'{module}: {len(measure.caught)} of {measure.summary.mutants} faults caught{sampled}'
