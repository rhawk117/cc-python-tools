"""Runs selected tests through the project's pytest command and reads per-test outcomes
from the JUnit report pytest writes.

Every run gets a fresh bytecode cache and Hypothesis storage directory. Otherwise a mutant
that keeps the file size within the same second loads stale bytecode, and failing examples
found against a mutant land in the project's example database.
"""

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Self
from xml.etree import ElementTree as ET

from test_harness.exception import BaselineFailedError, BaselineTimedOutError, NoTestsRanError

if TYPE_CHECKING:
    from collections.abc import Sequence
    from xml.etree.ElementTree import Element

    from test_harness.config import MutationSettings


def case_id(case: Element) -> str:
    return f'{case.get("classname")}::{case.get("name")}'


def case_failed(case: Element) -> bool:
    return case.find('failure') is not None or case.find('error') is not None


type BaselineProblem = NoTestsRanError | BaselineFailedError | BaselineTimedOutError


@dataclass(slots=True, kw_only=True, frozen=True)
class RunOutcome:
    passed: frozenset[str] = frozenset()
    failed: frozenset[str] = frozenset()
    timed_out: bool = False

    @classmethod
    def from_junit(cls, document: str) -> Self:
        report = ET.fromstring(document)  # noqa: S314 - pytest wrote this report in our scratch directory
        ran = [case for case in report.iter('testcase') if case.find('skipped') is None]
        failed = frozenset(map(case_id, filter(case_failed, ran)))
        return cls(passed=frozenset(map(case_id, ran)) - failed, failed=failed)

    @property
    def ran_tests(self) -> bool:
        return bool(self.passed or self.failed)

    @property
    def caught_fault(self) -> bool:
        return bool(self.failed) or self.timed_out

    def get_baseline_problem(self, settings: MutationSettings) -> BaselineProblem | None:
        if self.timed_out:
            return BaselineTimedOutError(timeout_seconds=settings.timeout_seconds)
        if self.failed:
            return BaselineFailedError(failing=self.failed)
        if not self.passed:
            return NoTestsRanError()
        return None


@dataclass(slots=True, kw_only=True, frozen=True)
class PytestRunner:
    root: Path
    settings: MutationSettings

    def run(self, tests: Sequence[str]) -> RunOutcome:
        with TemporaryDirectory(prefix='test-harness-run-') as scratch:
            report = Path(scratch).joinpath('junit.xml')
            try:
                subprocess.run(  # noqa: S603 - argv comes from the project's own config
                    self.argv(tests, report),
                    cwd=self.root,
                    env=self.environment(Path(scratch)),
                    capture_output=True,
                    timeout=self.settings.timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return RunOutcome(timed_out=True)
            if not report.is_file():
                return RunOutcome()
            return RunOutcome.from_junit(report.read_text(encoding='utf-8'))

    def argv(self, tests: Sequence[str], report: Path) -> list[str]:
        executable, *arguments = self.settings.command
        profile = self.settings.hypothesis_profile
        profile_option = [f'--hypothesis-profile={profile}'] if profile is not None else []
        return [
            shutil.which(executable) or executable,
            *arguments,
            *tests,
            '-p',
            'no:cacheprovider',
            '-q',
            '--tb=no',
            f'--junitxml={report}',
            *profile_option,
        ]

    def environment(self, scratch: Path) -> dict[str, str]:
        inherited = dict(os.environ)
        return inherited | {
            'PYTHONPYCACHEPREFIX': str(scratch.joinpath('pycache')),
            'HYPOTHESIS_STORAGE_DIRECTORY': str(scratch.joinpath('hypothesis')),
        }
