"""Finds the tests that pin a fixed bug, which an upgrade never deletes or rewrites.

A test is locked when it is marked `regression`, when its name or docstring names an issue
or a bug, or when a fix commit added it. When the file a fix commit changed is gone, its
tests are looked for by name in every file, because the file may have moved. The digest
covers the test's code without its formatting, so reformatting a file changes nothing and
editing the test does.
"""

import ast
import re
from dataclasses import dataclass
from hashlib import sha256
from itertools import chain
from typing import TYPE_CHECKING

from worker_orchestration.schemas.upgrade import LockedTest
from worker_orchestration.services.suites.examples import REGRESSION, SuiteModuleSurvey
from worker_orchestration.services.suites.worth import NamedTest

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from worker_orchestration.adapters.history import FixedFile
    from worker_orchestration.services.suites.examples import SuiteFunction

BUG_NAME = re.compile(r'(?:^|_)(?:issue|gh|bug|regression)(?:_|\d|$)', re.IGNORECASE)
BUG_TEXT = re.compile(r'#\d+|\b(?:issue|bug|gh)[ -]?\d+|\bregression\b', re.IGNORECASE)


def iter_tests(survey: SuiteModuleSurvey) -> Iterator[SuiteFunction]:
    yield from (
        function
        for function in survey.iter_test_functions()
        if function.node.name.startswith('test')
    )


def digest_test(function: SuiteFunction) -> str:
    return sha256(ast.unparse(function.node).encode()).hexdigest()


def map_digests(surveys: Sequence[SuiteModuleSurvey]) -> dict[NamedTest, str]:
    return {
        NamedTest(path=survey.relative_path, name=function.name): digest_test(function)
        for survey in surveys
        for function in iter_tests(survey)
    }


def list_test_names(source: str, path: str) -> frozenset[str]:
    survey = SuiteModuleSurvey.parse(source, path)
    if survey is None:
        return frozenset()

    return frozenset(function.name for function in iter_tests(survey))


def list_added_tests(fixed: FixedFile) -> frozenset[str]:
    return list_test_names(fixed.after, fixed.path).difference(
        list_test_names(fixed.before, fixed.path)
    )


def names_a_bug(function: SuiteFunction) -> bool:
    docstring = ast.get_docstring(function.node) or ''
    return bool(BUG_NAME.search(function.node.name) or BUG_TEXT.search(docstring))


@dataclass(slots=True, kw_only=True, frozen=True)
class RegressionSearch:
    surveys: Sequence[SuiteModuleSurvey]
    fixed_files: Sequence[FixedFile] = ()

    def list_current_paths(self, fixed: FixedFile) -> list[str]:
        paths = [survey.relative_path for survey in self.surveys]
        if fixed.path in paths:
            return [fixed.path]

        return paths

    def map_fix_subjects(self) -> dict[NamedTest, str]:
        return {
            NamedTest(path=path, name=name): fixed.subject
            for fixed in self.fixed_files
            for name in list_added_tests(fixed)
            for path in self.list_current_paths(fixed)
        }

    def lock_module(
        self, survey: SuiteModuleSurvey, fix_subjects: dict[NamedTest, str]
    ) -> Iterator[LockedTest]:
        marked = survey.find_names_marked(REGRESSION)
        for function in iter_tests(survey):
            test = NamedTest(path=survey.relative_path, name=function.name)
            reasons = (
                'marked regression' if function.name in marked else '',
                'names a bug' if names_a_bug(function) else '',
                f'added by "{fix_subjects[test]}"' if test in fix_subjects else '',
            )
            if reason := next(filter(None, reasons), ''):
                yield LockedTest(
                    path=test.path, name=test.name, reason=reason, digest=digest_test(function)
                )

    def lock_tests(self) -> list[LockedTest]:
        fix_subjects = self.map_fix_subjects()
        locked = (self.lock_module(survey, fix_subjects) for survey in self.surveys)
        return list(chain.from_iterable(locked))


def name_locked(locked: Sequence[LockedTest]) -> frozenset[NamedTest]:
    return frozenset(NamedTest(path=test.path, name=test.name) for test in locked)
