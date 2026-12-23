"""Runs the whole suite once and reads its outcome and wall time from pytest's JUnit report."""

import shlex
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self
from xml.etree import ElementTree as ET

from test_harness.adapters.runner import RunOutcome

from worker_orchestration.core.exception import CommandTimeoutError
from worker_orchestration.core.upgrade_exception import SuiteDidNotRunError

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from worker_orchestration.core.exception import OrchestrationError
    from worker_orchestration.core.interfaces import CommandRunner

OUTPUT_TAIL = 400


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteRun:
    seconds: float
    passed: frozenset[str] = frozenset()
    failed: frozenset[str] = frozenset()

    @classmethod
    def from_junit(cls, document: str) -> Self:
        outcome = RunOutcome.from_junit(document)
        report = ET.fromstring(document)  # noqa: S314 - pytest wrote this report in the state folder
        seconds = sum(float(suite.get('time', '0')) for suite in report.iter('testsuite'))
        return cls(seconds=seconds, passed=outcome.passed, failed=outcome.failed)


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteRunner:
    runner: CommandRunner
    pytest_command: Sequence[str]
    folder: Path
    report: Path

    @property
    def command(self) -> str:
        folder, report = shlex.quote(str(self.folder)), shlex.quote(str(self.report))
        return f'cd {folder} && {shlex.join(self.pytest_command)} -q --junitxml={report}'

    def run_suite(self) -> SuiteRun | OrchestrationError:
        self.report.unlink(missing_ok=True)
        outcome = self.runner.run_command(self.command)
        if isinstance(outcome, CommandTimeoutError):
            return outcome

        if not self.report.is_file():
            return SuiteDidNotRunError(output=outcome.output[-OUTPUT_TAIL:].strip())

        suite = SuiteRun.from_junit(self.report.read_text('utf-8'))
        if not suite.passed and not suite.failed:
            return SuiteDidNotRunError(output=outcome.output[-OUTPUT_TAIL:].strip())

        return suite
