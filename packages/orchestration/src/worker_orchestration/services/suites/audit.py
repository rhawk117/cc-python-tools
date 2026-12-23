"""Surveys a test suite and the code it tests for Hypothesis candidates and dead weight.

A scan numbers parametrize tables, example clusters, round-trip pairs and state-machine
candidates in the scope, and leaves out the locked tests. A shape is already covered when a
test module that imports Hypothesis names it, or, for a state machine, a module that imports
RuleBasedStateMachine. Files that do not parse are left to the conventions scan.

Dead weight comes from the measured modules, and is worked out again each time one is added,
because a test that looks dead beside one module can be the only check of another. So a test
is judged only when every module its file covers was measured in full.
"""

import ast
from dataclasses import dataclass, field
from functools import reduce
from itertools import chain, filterfalse
from pathlib import Path
from typing import TYPE_CHECKING

import msgspec

from worker_orchestration.schemas.candidate_rules import CandidateRule
from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.schemas.suite_options import SuiteOptions
from worker_orchestration.services.findings.instructions import InstructionCatalog
from worker_orchestration.services.suites.examples import (
    CaseTableFinder,
    ExampleClusterFinder,
    SuiteModuleSurvey,
)
from worker_orchestration.services.suites.shapes import CoveredNames, SourceShapes
from worker_orchestration.services.suites.subjects import map_test_lines
from worker_orchestration.services.suites.worth import WorthLedger

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from worker_orchestration.adapters.repository import GitWorkspace
    from worker_orchestration.schemas.findings import Finding, FindingDraft
    from worker_orchestration.schemas.upgrade import MeasuredSuite
    from worker_orchestration.services.python_scope import PythonScope
    from worker_orchestration.services.suites.worth import NamedTest

STATE_MACHINE_BASE = 'hypothesis.stateful.RuleBasedStateMachine'


def collect_names(tree: ast.Module) -> frozenset[str]:
    names = (node.id for node in ast.walk(tree) if isinstance(node, ast.Name))
    attributes = (node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute))
    return frozenset(chain(names, attributes))


def imports_hypothesis(survey: SuiteModuleSurvey) -> bool:
    imported = survey.import_map.aliases.values()
    return any(name.startswith('hypothesis') for name in imported)


def imports_state_machine(survey: SuiteModuleSurvey) -> bool:
    return STATE_MACHINE_BASE in survey.import_map.aliases.values()


def collect_covered_names(surveys: Sequence[SuiteModuleSurvey]) -> CoveredNames:
    property_trees = (survey.tree for survey in surveys if imports_hypothesis(survey))
    machine_trees = (survey.tree for survey in surveys if imports_state_machine(survey))
    return CoveredNames(
        property_names=frozenset().union(*map(collect_names, property_trees)),
        machine_names=frozenset().union(*map(collect_names, machine_trees)),
    )


def identify_draft(draft: FindingDraft | Finding) -> tuple[str, str, tuple[str, ...]]:
    return (draft.path, draft.rule, tuple(draft.subjects))


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteCoverage:
    measured: MeasuredSuite
    modules_by_test: dict[str, frozenset[str]]
    project_folder: str = ''

    @property
    def judged_paths(self) -> frozenset[str]:
        complete = self.measured.complete_modules
        return frozenset(
            path for path, modules in self.modules_by_test.items() if modules.issubset(complete)
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteLineIndex:
    surveys: Sequence[SuiteModuleSurvey]

    @property
    def lines_by_path(self) -> dict[str, dict[str, int]]:
        return {survey.relative_path: map_test_lines(survey) for survey in self.surveys}

    def place_draft(self, draft: FindingDraft) -> FindingDraft:
        test_lines = self.lines_by_path.get(draft.path, {})
        [test_name] = draft.subjects
        line = test_lines.get(test_name, draft.line)
        return msgspec.structs.replace(draft, line=line)


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteAuditor:
    workspace: GitWorkspace
    python_scope: PythonScope
    locked: frozenset[NamedTest] = frozenset()
    options: SuiteOptions = field(default_factory=SuiteOptions)

    def read_survey(self, path: Path) -> SuiteModuleSurvey | None:
        return SuiteModuleSurvey.read(path, self.workspace.describe_relative(path))

    def survey_tests(self, test_files: Iterable[Path]) -> list[SuiteModuleSurvey]:
        return list(filter(None, map(self.read_survey, test_files)))

    def read_shapes(self, path: Path, covered: CoveredNames) -> SourceShapes | None:
        survey = self.read_survey(path)
        if survey is None:
            return None

        return SourceShapes(
            relative_path=survey.relative_path,
            tree=survey.tree,
            covered=covered,
            options=self.options,
        )

    def draft_test_candidates(self, surveys: Sequence[SuiteModuleSurvey]) -> Iterator[FindingDraft]:
        for survey in surveys:
            kept_tests = frozenset(
                test.name for test in self.locked if test.path == survey.relative_path
            )
            table_finder = CaseTableFinder(survey=survey, kept_tests=kept_tests)
            yield from table_finder.find_parametrize_tables()
            cluster_finder = ExampleClusterFinder(
                survey=survey, kept_tests=kept_tests, options=self.options
            )
            yield from cluster_finder.find_example_clusters()

    def draft_source_candidates(
        self, source_files: Iterable[Path], covered: CoveredNames
    ) -> Iterator[FindingDraft]:
        for source_path in source_files:
            if shapes := self.read_shapes(source_path, covered):
                yield from shapes.find_round_trips()
                yield from shapes.find_state_machines()

    def scan_files(self, python_files: Sequence[Path]) -> FindingsRecord:
        test_files = list(filter(self.python_scope.is_test_file, python_files))
        surveys = self.survey_tests(test_files)
        source_files = filterfalse(self.python_scope.is_test_file, python_files)
        drafts = chain(
            self.draft_test_candidates(surveys),
            self.draft_source_candidates(source_files, collect_covered_names(surveys)),
        )
        scope = tuple(map(self.workspace.describe_relative, python_files))
        instruction_catalog = InstructionCatalog(root=self.workspace.root)
        empty_record = FindingsRecord(
            scope=scope,
            test_paths=frozenset(map(self.workspace.describe_relative, test_files)),
            instruction_files=instruction_catalog.map_governed_paths(scope),
        )
        return reduce(FindingsRecord.add_draft, drafts, empty_record)

    def draft_dead_weight(
        self, record: FindingsRecord, coverage: SuiteCoverage
    ) -> list[FindingDraft]:
        test_files = map(self.workspace.root.joinpath, sorted(record.test_paths))
        test_lines = SuiteLineIndex(surveys=self.survey_tests(filter(Path.is_file, test_files)))
        ledger = WorthLedger(
            test_paths=record.test_paths,
            regression_tests=self.locked,
            project_folder=coverage.project_folder,
        )
        judged_paths = coverage.judged_paths
        summaries = [measure.summary for measure in coverage.measured.modules.values()]
        return [
            test_lines.place_draft(draft)
            for draft in ledger.draft_dead_weight(summaries)
            if draft.path in judged_paths
        ]

    def refresh_dead_weight(
        self, record: FindingsRecord, coverage: SuiteCoverage
    ) -> FindingsRecord:
        drafts = {identify_draft(item): item for item in self.draft_dead_weight(record, coverage)}
        current = tuple(
            finding
            for finding in record.findings
            if finding.rule != CandidateRule.DEAD_WEIGHT
            or not finding.is_open
            or identify_draft(finding) in drafts
        )
        kept = msgspec.structs.replace(record, findings=current)
        recorded = {identify_draft(finding) for finding in kept.findings}
        added = (draft for identity, draft in drafts.items() if identity not in recorded)
        return reduce(FindingsRecord.add_draft, added, kept)
