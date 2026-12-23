"""Turns picked suite-audit candidates into a plan of tiny slices, one change each.

Every slice goes to hypothetically and is one change to one file: rewrite one
parametrize table or one example cluster as a property, delete a few dead tests, add one
round-trip or other property, or add one state machine. Candidates are checked against
the rule table before planning, so every slice factory can rely on its rule's subjects.
Deletions come in batches of a few tests per file, and a dead test that a picked rewrite
replaces is left to the rewrite. New properties go to `test_<module>_properties.py` and
machines to `test_<module>_machine.py`, beside the tests that already import the
module, or under `tests/unit/` when none do. Slices that touch the same file run one
after another, in the rule table's order.

A slice's claim is the orchestrator's to write after reading the code, so behaviors that
need one start with the FILL IN marker and the plan check refuses them until written.
"""

from dataclasses import dataclass, field
from itertools import batched, chain, filterfalse, groupby
from operator import attrgetter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Self

import msgspec

from worker_orchestration.schemas.candidate_rules import CandidateRule
from worker_orchestration.schemas.plans import UNFINISHED_MARKER, PlannedWork, WorkSlice
from worker_orchestration.schemas.suite_options import SuiteOptions

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from worker_orchestration.schemas.findings import Finding
    from worker_orchestration.services.findings.module_location import ModuleLocator

DEFAULT_TEST_FOLDER = PurePosixPath('tests', 'unit')
UPGRADE_GOAL = 'Move the test suite to properties and state machines, minus dead weight.'
REWRITE_DONE_WHEN = (
    'The property and its @example pins pass under uv run pytest, test-harness check '
    'reports nothing for this file, and the hand-written cases are gone.'
)
DELETE_DONE_WHEN = (
    'The listed tests are gone, along with fixtures and imports only they used, and '
    'the rest of the file passes under uv run pytest.'
)
PROPERTY_DONE_WHEN = (
    'The new property passes under uv run pytest and test-harness check reports '
    'nothing for this file.'
)
MACHINE_DONE_WHEN = (
    'The state machine passes, test-harness check reports nothing for its file, and the '
    'mutation run against the module reports no open survivors.'
)


def slug_path(path: str) -> str:
    stem_path = PurePosixPath(path).with_suffix('').as_posix()
    return stem_path.replace('/', '-').replace('_', '-').lower()


def rank_candidate(candidate: Finding) -> tuple[int, int]:
    return (CandidateRule(candidate.rule).shape.plan_order, candidate.number)


def describe_candidate(candidate: Finding) -> str:
    return f'L{candidate.line} {candidate.rule}: {candidate.message}'


def describe_names(names: Sequence[str]) -> str:
    return ', '.join(names)


def chain_same_file_slices(slices: Sequence[WorkSlice]) -> list[WorkSlice]:
    last_slice_by_file: dict[str, str] = {}
    chained_slices: list[WorkSlice] = []
    for work_slice in slices:
        earlier = {
            last_slice_by_file[path] for path in work_slice.files if path in last_slice_by_file
        }
        chained_slices.append(msgspec.structs.replace(work_slice, after=tuple(sorted(earlier))))
        last_slice_by_file.update(dict.fromkeys(work_slice.files, work_slice.name))
    return chained_slices


@dataclass(slots=True, kw_only=True, frozen=True)
class RewriteCoverage:
    rewritten_tests: frozenset[tuple[str, str]]

    @classmethod
    def of(cls, picked: Iterable[Finding]) -> Self:
        return cls(
            rewritten_tests=frozenset(
                (item.path, name)
                for item in picked
                if CandidateRule(item.rule).is_rewrite
                for name in item.subjects
            )
        )

    def supersedes(self, candidate: Finding) -> bool:
        if candidate.rule != CandidateRule.DEAD_WEIGHT:
            return False

        tests = {(candidate.path, name) for name in candidate.subjects}
        return tests.issubset(self.rewritten_tests)


@dataclass(slots=True, kw_only=True, frozen=True)
class PropertyPlacement:
    test_paths: frozenset[str]
    module_locator: ModuleLocator
    test_sources: dict[str, str]

    def locate_test_module(self, test_path: str) -> str | None:
        return self.module_locator.locate_module(self.test_sources.get(test_path, ''))

    def find_neighbour_folder(self, module: str) -> PurePosixPath:
        neighbours = sorted(
            path for path in self.test_paths if self.locate_test_module(path) == module
        )
        neighbour = next(iter(neighbours), None)
        if neighbour is None:
            return DEFAULT_TEST_FOLDER

        return PurePosixPath(neighbour).parent

    def place_new_test(self, module: str, suffix: str) -> str:
        stem = PurePosixPath(module).stem
        folder = self.find_neighbour_folder(module)
        return folder.joinpath(f'test_{stem}_{suffix}.py').as_posix()


@dataclass(slots=True, kw_only=True, frozen=True)
class UpgradePlanner:
    test_placement: PropertyPlacement
    options: SuiteOptions = field(default_factory=SuiteOptions)

    def create_rewrite_slice(self, candidate: Finding) -> WorkSlice:
        names = describe_names(candidate.subjects)
        return WorkSlice(
            name=f'rewrite-{slug_path(candidate.path)}-{candidate.number}',
            agent='hypothetically',
            files=(candidate.path,),
            behavior=(
                f'{UNFINISHED_MARKER}: the property that replaces {names}: what it '
                'claims for every input, the strategy for those inputs, and the cases '
                'to pin with @example.'
            ),
            done_when=REWRITE_DONE_WHEN,
            module=self.test_placement.locate_test_module(candidate.path),
            tests=(candidate.path,),
            findings=(describe_candidate(candidate),),
        )

    def create_deletion_slice(self, path: str, batch: Sequence[Finding]) -> WorkSlice:
        [first, *_] = batch
        names = describe_names([name for item in batch for name in item.subjects])
        return WorkSlice(
            name=f'delete-{slug_path(path)}-{first.number}',
            agent='hypothetically',
            files=(path,),
            behavior=(
                f'Delete {names} from {path}. Nothing else in the file changes, except '
                'fixtures and imports that only these tests used.'
            ),
            done_when=DELETE_DONE_WHEN,
            module=self.test_placement.locate_test_module(path),
            tests=(path,),
            findings=tuple(map(describe_candidate, batch)),
        )

    def create_round_trip_slice(self, candidate: Finding) -> WorkSlice:
        forward, backward = candidate.subjects
        return WorkSlice(
            name=f'roundtrip-{slug_path(candidate.path)}-{candidate.number}',
            agent='hypothetically',
            files=(self.test_placement.place_new_test(candidate.path, 'properties'),),
            behavior=(
                f'{UNFINISHED_MARKER}: for which inputs {backward} undoes {forward}, '
                'and the strategy that generates them.'
            ),
            done_when=PROPERTY_DONE_WHEN,
            module=candidate.path,
            findings=(describe_candidate(candidate),),
        )

    def create_machine_slice(self, candidate: Finding) -> WorkSlice:
        class_name, *methods = candidate.subjects
        return WorkSlice(
            name=f'machine-{slug_path(candidate.path)}-{candidate.number}',
            agent='hypothetically',
            files=(self.test_placement.place_new_test(candidate.path, 'machine'),),
            behavior=(
                f'{UNFINISHED_MARKER}: the model kept beside {class_name}, a rule for '
                f'each of {describe_names(methods)}, and the invariant that compares '
                'them.'
            ),
            done_when=MACHINE_DONE_WHEN,
            module=candidate.path,
            findings=(describe_candidate(candidate),),
        )

    def create_property_slice(self, candidate: Finding) -> WorkSlice:
        subjects = describe_names(candidate.subjects)
        return WorkSlice(
            name=f'property-{slug_path(candidate.path)}-{candidate.number}',
            agent='hypothetically',
            files=(self.test_placement.place_new_test(candidate.path, 'properties'),),
            behavior=(
                f'{UNFINISHED_MARKER}: the property about {subjects}: what holds for '
                'every input, and the strategy that generates those inputs.'
            ),
            done_when=PROPERTY_DONE_WHEN,
            module=candidate.path,
            findings=(describe_candidate(candidate),),
        )

    def create_candidate_slice(self, candidate: Finding) -> WorkSlice:
        rule = CandidateRule(candidate.rule)
        if rule is CandidateRule.ROUND_TRIP:
            return self.create_round_trip_slice(candidate)

        if rule is CandidateRule.STATE_MACHINE:
            return self.create_machine_slice(candidate)

        if rule is CandidateRule.PROPERTY:
            return self.create_property_slice(candidate)

        return self.create_rewrite_slice(candidate)

    def iter_deletion_slices(self, candidates: Sequence[Finding]) -> Iterator[WorkSlice]:
        dead_weight = sorted(
            (item for item in candidates if item.rule == CandidateRule.DEAD_WEIGHT),
            key=attrgetter('path', 'number'),
        )
        for path, group in groupby(dead_weight, key=attrgetter('path')):
            yield from (
                self.create_deletion_slice(path, batch)
                for batch in batched(group, self.options.deletion_batch_size, strict=False)
            )

    def create_upgrade_plan(self, picked: Sequence[Finding]) -> PlannedWork:
        rewrites = RewriteCoverage.of(picked)
        ordered = sorted(filterfalse(rewrites.supersedes, picked), key=rank_candidate)
        candidate_slices = (
            self.create_candidate_slice(item)
            for item in ordered
            if item.rule != CandidateRule.DEAD_WEIGHT
        )
        slices = chain_same_file_slices(
            list(chain(self.iter_deletion_slices(ordered), candidate_slices))
        )
        return PlannedWork(goal=UPGRADE_GOAL, slices=tuple(slices))
