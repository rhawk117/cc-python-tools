"""Surveys a test suite and the code it tests for Hypothesis candidates and dead weight.

A scan numbers parametrize tables, example clusters, round-trip pairs and state-machine
candidates in the scope. Adding mutation reports numbers the dead weight. A shape is
already covered when a test module that imports Hypothesis names it, or, for a state
machine, a module that imports RuleBasedStateMachine. Files that do not parse are left
to the conventions scan.
"""

import ast
from dataclasses import dataclass, field
from functools import reduce
from itertools import chain, filterfalse
from pathlib import Path
from typing import TYPE_CHECKING

import msgspec

from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.schemas.suite_options import SuiteOptions
from worker_orchestration.services.findings.instructions import InstructionCatalog
from worker_orchestration.services.suites.examples import (
    REGRESSION,
    CaseTableFinder,
    ExampleClusterFinder,
    SuiteModuleSurvey,
)
from worker_orchestration.services.suites.shapes import CoveredNames, SourceShapes
from worker_orchestration.services.suites.worth import NamedTest, WorthLedger

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from test_harness.services.value.report import CampaignSummary

    from worker_orchestration.adapters.repository import GitWorkspace
    from worker_orchestration.schemas.findings import Finding, FindingDraft
    from worker_orchestration.services.python_scope import PythonScope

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


def map_test_lines(survey: SuiteModuleSurvey) -> dict[str, int]:
    return {function.name: function.node.lineno for function in survey.iter_test_functions()}


def list_regression_tests(survey: SuiteModuleSurvey) -> Iterator[NamedTest]:
    yield from (
        NamedTest(path=survey.relative_path, name=name)
        for name in survey.find_names_marked(REGRESSION)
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
            yield from CaseTableFinder(survey=survey).find_parametrize_tables()
            cluster_finder = ExampleClusterFinder(survey=survey, options=self.options)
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

    def add_worth(
        self, record: FindingsRecord, reports: Sequence[CampaignSummary]
    ) -> FindingsRecord:
        test_files = map(self.workspace.root.joinpath, sorted(record.test_paths))
        surveys = self.survey_tests(filter(Path.is_file, test_files))
        ledger = WorthLedger(
            test_paths=record.test_paths,
            regression_tests=frozenset(chain.from_iterable(map(list_regression_tests, surveys))),
        )
        recorded = {identify_draft(finding) for finding in record.findings}
        test_lines = SuiteLineIndex(surveys=surveys)
        drafts = (
            test_lines.place_draft(draft)
            for draft in ledger.draft_dead_weight(reports)
            if identify_draft(draft) not in recorded
        )
        return reduce(FindingsRecord.add_draft, drafts, record)
