"""Mutation campaign: runs the chosen tests against each mutant of one source file inside
a scratch worktree, and credits every kill to the tests that failed.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from test_harness.services.value.mutation import MutantGenerator

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Iterator
    from pathlib import Path

    from test_harness.adapters.runner import PytestRunner, RunOutcome
    from test_harness.services.value.mutation import Mutant


@dataclass(slots=True, kw_only=True, frozen=True)
class MutantResult:
    mutant: Mutant
    killed_by: frozenset[str]
    timed_out: bool

    @property
    def survived(self) -> bool:
        return not (self.killed_by or self.timed_out)


@contextmanager
def mutated_file(path: Path, source: str) -> Generator[None]:
    original = path.read_bytes()
    path.write_text(source, encoding='utf-8')
    try:
        yield
    finally:
        path.write_bytes(original)


@dataclass(slots=True, kw_only=True, frozen=True)
class MutationCampaign:
    runner: PytestRunner
    target: Path
    tests: tuple[str, ...]

    def run_baseline(self) -> RunOutcome:
        return self.runner.run(self.tests)

    def iter_mutants(self, function_name: str | None) -> Iterator[Mutant]:
        source = self.target.read_text(encoding='utf-8')
        return MutantGenerator(source=source, function_name=function_name).iter_mutants()

    def iter_results(self, mutants: Iterable[Mutant]) -> Iterator[MutantResult]:
        yield from map(self.evaluate_mutant, mutants)

    def evaluate_mutant(self, mutant: Mutant) -> MutantResult:
        with mutated_file(self.target, mutant.source):
            outcome = self.runner.run(self.tests)
        return MutantResult(mutant=mutant, killed_by=outcome.failed, timed_out=outcome.timed_out)
