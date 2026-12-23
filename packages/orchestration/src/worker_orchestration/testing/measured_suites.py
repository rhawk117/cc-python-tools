"""Test support for measurements: a measured suite built from the faults it caught and missed."""

from test_harness.services.value.report import CampaignSummary, MutantOutcome

from worker_orchestration.schemas.upgrade import MeasuredSuite, ModuleMeasure

MEASURED_MODULE = 'src/a.py'


def create_measured_suite(caught: frozenset[str], survivors: frozenset[str]) -> MeasuredSuite:
    labels = sorted(caught | survivors)
    summary = CampaignSummary(
        mutants=len(labels),
        killed=len(caught),
        timed_out=0,
        score=0.0,
        tests=(),
        survivors=tuple(sorted(survivors)),
        outcomes=tuple(MutantOutcome(label=label, killed_by=()) for label in labels),
    )
    measure = ModuleMeasure(tests=('tests/test_a.py',), max_mutants=60, summary=summary)
    return MeasuredSuite(modules={MEASURED_MODULE: measure})
