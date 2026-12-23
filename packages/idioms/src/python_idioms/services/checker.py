"""Checks Python files against the idiom catalog and the catalog against its examples.

Hidden files and folders, `__pycache__` and whatever the project's .gitignore files ignore are
skipped. A file that does not parse yields one syntax-error report instead of stopping the run.
"""

import ast
import difflib
from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING, Self

from python_agent_tools_core.services.gitignore import ProjectWalker

from python_idioms.core.exception import (
    SelfCheckFindingError,
    StaleReferenceError,
)
from python_idioms.schemas.domain import IdiomRule, get_bundled_rules_file
from python_idioms.schemas.rules import Catalog, load_catalog
from python_idioms.services.matching import IdiomIndex
from python_idioms.services.policy import IdiomRulePolicy, create_rule_policy
from python_idioms.services.reference import render_reference_table
from python_idioms.services.reports import create_syntax_error_report

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from importlib.resources.abc import Traversable
    from pathlib import Path

    from python_idioms.core.exception import (
        IdiomCheckError,
    )
    from python_idioms.schemas.domain import IdiomCatalog
    from python_idioms.schemas.reports import FindingReport

SKIPPED_PATTERNS = ('.*', '__pycache__/')


def read_lines(path: Path) -> list[str]:
    if not path.is_file():
        return []

    return path.read_text('utf-8').splitlines(keepends=True)


def create_self_check_error(report: FindingReport) -> SelfCheckFindingError:
    return SelfCheckFindingError(location=report.location, rule_name=report.rule)


def find_python_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]

    folder = path.resolve()
    files = ProjectWalker(root=folder, default_patterns=SKIPPED_PATTERNS).iter_files(folder)
    return sorted(path.joinpath(file.relative_to(folder)) for file in files if file.suffix == '.py')


@dataclass(slots=True, kw_only=True, frozen=True)
class IdiomChecker:
    catalog: IdiomCatalog
    idiom_index: IdiomIndex

    @classmethod
    def from_rules(cls, rules_file: Traversable | None = None) -> Self:
        catalog = load_catalog(rules_file or get_bundled_rules_file(), Catalog[IdiomRule])
        return cls(catalog=catalog, idiom_index=IdiomIndex().mount(catalog.rules))

    def check_source_path(self, source_path: Path) -> list[FindingReport]:
        source_text = source_path.read_text('utf-8')
        try:
            tree = ast.parse(source_text, filename=source_path)
        except SyntaxError as error:
            return [create_syntax_error_report(source_path, error)]

        findings = self.idiom_index.find_findings(tree)
        return [finding.create_report(source_path, source_text) for finding in findings]

    def find_reports(self, paths: Iterable[Path]) -> list[FindingReport]:
        source_paths = chain.from_iterable(map(find_python_files, paths))
        return list(chain.from_iterable(map(self.check_source_path, source_paths)))


@dataclass(slots=True, kw_only=True, frozen=True)
class CatalogVerification:
    idiom_checker: IdiomChecker
    reference_path: Path
    self_check_paths: Sequence[Path]

    def get_reference_problem(self) -> StaleReferenceError | None:
        expected_table = render_reference_table(self.idiom_checker.catalog)
        difference = ''.join(
            difflib.unified_diff(
                read_lines(self.reference_path),
                expected_table.splitlines(keepends=True),
                fromfile=str(self.reference_path),
                tofile='table command output',
            )
        )
        if not difference:
            return None

        return StaleReferenceError(path=self.reference_path, difference=difference)

    def find_self_check_errors(self) -> list[SelfCheckFindingError]:
        reports = self.idiom_checker.find_reports(self.self_check_paths)
        return list(map(create_self_check_error, reports))

    def find_rule_issues(self) -> list[IdiomCheckError]:
        rule_policies = map(create_rule_policy, self.idiom_checker.catalog.rules)
        return list(chain.from_iterable(map(IdiomRulePolicy.get_rule_issues, rule_policies)))

    def get_catalog_issues(self) -> list[IdiomCheckError]:
        issues = list(chain(self.find_rule_issues(), self.find_self_check_errors()))
        if reference_problem := self.get_reference_problem():
            issues.append(reference_problem)

        return issues
