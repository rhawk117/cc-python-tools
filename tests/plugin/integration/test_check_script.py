"""Run check_script.py as a child process and read its structural findings."""

import asyncio
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

HEADER = '# /// script\n# requires-python = ">=3.12"\n# dependencies = []\n# ///\n'
GOOD_SCRIPT = (
    HEADER
    + """import argparse
import logging

logger = logging.getLogger(__name__)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
"""
)
ASYNC_MAIN = (
    'async def main() -> int:\n    return 0\n\nif __name__ == "__main__":\n'
    '    raise SystemExit(main())\n'
)
ALL_STRUCTURAL_FAILURES = 'FAILED: pep723, cli, dry-run, logging, main'


@dataclass(slots=True, kw_only=True, frozen=True)
class CheckerRun:
    exit_code: int | None
    lines: tuple[str, ...]
    errors: str

    def has_line(self, start: str) -> bool:
        return any(line.startswith(start) for line in self.lines)


@dataclass(slots=True, kw_only=True, frozen=True)
class Checker:
    program: Path
    folder: Path

    def write_script(self, text: str) -> Path:
        path = self.folder.joinpath('script.py')
        path.write_text(text, encoding='utf-8')
        return path

    async def check(self, path: Path) -> CheckerRun:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(self.program),
            str(path),
            '--no-tools',
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        return CheckerRun(
            exit_code=process.returncode,
            lines=tuple(stdout.decode().splitlines()),
            errors=stderr.decode(),
        )

    async def check_text(self, text: str) -> CheckerRun:
        return await self.check(self.write_script(text))


@dataclass(slots=True, kw_only=True, frozen=True)
class FragmentCase:
    check: str
    text: str


@pytest.fixture
def checker(repository_root: Path, tmp_path: Path) -> Checker:
    program = repository_root.joinpath('skills', 'automate-task', 'scripts', 'check_script.py')
    return Checker(program=program, folder=tmp_path)


@pytest.mark.integration
@pytest.mark.anyio
class TestStructuralLines:
    violations = (
        FragmentCase(check='pep723', text='print(1)\n'),
        FragmentCase(check='pep723', text='# /// script\n# dependencies = []\n# ///\nprint(1)\n'),
        FragmentCase(check='cli', text='import os\n'),
        FragmentCase(check='dry-run', text="import argparse\nflag = '--other'\n"),
        FragmentCase(check='logging', text='import os\n'),
        FragmentCase(check='logging', text='import logging\nlogging.info("x")\n'),
        FragmentCase(check='logging', text='import structlog\nlog = structlog.getLogger()\n'),
        FragmentCase(check='main', text='import os\n'),
        FragmentCase(check='main', text='def main():\n    return 0\n'),
        FragmentCase(check='main', text='def main() -> int:\n    return 0\n'),
        FragmentCase(check='workers', text='import threading\n'),
        FragmentCase(check='workers', text='from concurrent import futures\n'),
        FragmentCase(check='workers', text='import multiprocessing.pool\n'),
        FragmentCase(check='no-shell', text='run(["x"], shell=True)\n'),
        FragmentCase(check='subprocess-timeout', text='import subprocess\nsubprocess.run(["x"])\n'),
        FragmentCase(check='subprocess-timeout', text='from subprocess import run\nrun(["x"])\n'),
        FragmentCase(check='subprocess-timeout', text='import subprocess as sp\nsp.run(["x"])\n'),
        FragmentCase(
            check='subprocess-timeout',
            text='from subprocess import check_output as out\nout(["x"])\n',
        ),
    )
    conforming = (
        FragmentCase(check='pep723', text=HEADER),
        FragmentCase(check='cli', text='import click\n'),
        FragmentCase(check='dry-run', text="flag = '--dry-run'\n"),
        FragmentCase(
            check='logging', text='import logging\nlogger = logging.getLogger(__name__)\n'
        ),
        FragmentCase(
            check='logging', text='from logging import getLogger\nlogger = getLogger(__name__)\n'
        ),
        FragmentCase(
            check='logging', text='import logging as log\nlogger = log.getLogger(__name__)\n'
        ),
        FragmentCase(check='main', text=ASYNC_MAIN),
        FragmentCase(check='workers', text="import asyncio\nflag = '--workers'\n"),
        FragmentCase(check='no-shell', text='run(["x"], shell=False)\nrun(["y"], shell=flag)\n'),
        FragmentCase(
            check='subprocess-timeout',
            text='import subprocess\nsubprocess.run(["x"], timeout=3)\nother.run(["y"])\n',
        ),
        FragmentCase(
            check='subprocess-timeout', text='from subprocess import run\nrun(["x"], timeout=3)\n'
        ),
    )

    async def test_each_violation_prints_a_failed_line(self, checker: Checker) -> None:
        missed = {
            case.text
            for case in self.violations
            if not (await checker.check_text(case.text)).has_line(f'FAIL {case.check}: ')
        }

        assert missed == set()

    async def test_each_conforming_fragment_prints_a_passed_line(self, checker: Checker) -> None:
        missed = {
            case.text
            for case in self.conforming
            if not (await checker.check_text(case.text)).has_line(f'PASS {case.check}: ')
        }

        assert missed == set()

    async def test_a_logger_from_another_module_is_told_how_to_create_one(
        self, checker: Checker
    ) -> None:
        run = await checker.check_text('import structlog\nlog = structlog.getLogger()\n')

        assert run.has_line('FAIL logging: create logger')

    async def test_violation_details_name_the_offending_lines(self, checker: Checker) -> None:
        run = await checker.check_text('import subprocess\nsubprocess.run(["x"], shell=True)\n')
        details = {
            'FAIL no-shell: shell=True on lines [2]',
            'FAIL subprocess-timeout: add timeout= on lines [2]',
        }

        assert details - set(run.lines) == set()


@pytest.mark.integration
@pytest.mark.anyio
class TestVerdict:
    async def test_a_conforming_script_exits_zero(self, checker: Checker) -> None:
        run = await checker.check_text(GOOD_SCRIPT)
        expected = {
            'PASS pep723: inline metadata with requires-python',
            'SKIP workers: script is sequential',
        }

        assert run.exit_code == 0
        assert run.lines[-1] == 'ALL REQUIRED CHECKS PASSED'
        assert expected - set(run.lines) == set()

    async def test_a_failing_script_exits_one_and_names_the_checks(self, checker: Checker) -> None:
        run = await checker.check_text('print(1)\n')

        assert run.exit_code == 1
        assert run.lines[-1] == ALL_STRUCTURAL_FAILURES

    async def test_the_unchanged_template_passes(
        self, checker: Checker, repository_root: Path
    ) -> None:
        template = repository_root.joinpath(
            'skills', 'automate-task', 'assets', 'script.template.py'
        )

        run = await checker.check(template)

        assert run.exit_code == 0
        assert run.lines[-1] == 'ALL REQUIRED CHECKS PASSED'

    async def test_the_checked_script_is_never_run(self, checker: Checker, tmp_path: Path) -> None:
        marker = tmp_path.joinpath('ran')

        await checker.check_text(f'open({str(marker)!r}, "w")\n')

        assert not marker.exists()


@pytest.mark.integration
@pytest.mark.anyio
class TestUnreadableScript:
    contents = (b'def (:\n', b'\xff\xfe')

    async def assert_unreadable(self, checker: Checker, path: Path) -> None:
        __tracebackhide__ = True
        run = await checker.check(path)

        assert run.exit_code == 2
        assert set(run.lines) == set()
        assert run.errors.startswith(f'ERROR cannot check {path}: ')
        assert 'Traceback' not in run.errors

    async def test_a_missing_file_logs_the_message_only(
        self, checker: Checker, tmp_path: Path
    ) -> None:
        await self.assert_unreadable(checker, tmp_path.joinpath('absent.py'))

    async def test_a_file_that_cannot_be_parsed_is_unreadable(
        self, checker: Checker, tmp_path: Path
    ) -> None:
        path = tmp_path.joinpath('broken.py')

        for content in self.contents:
            path.write_bytes(content)
            await self.assert_unreadable(checker, path)
