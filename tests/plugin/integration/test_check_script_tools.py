"""Run check_script.py with stand-in ruff, ty and uvx executables as its whole PATH."""

import asyncio
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

CLEAN = 'exit 0'
HANGS = 'exec /bin/sleep 30'
HANGS_IN_A_CHILD = '/bin/sleep 30\nexit 0'
UNFETCHABLE = "echo 'No solution found when resolving' >&2\nexit 1"
FETCHED_THEN_FAILING = 'case "$2" in --version) exit 0 ;; esac\necho bad\nexit 1'


@dataclass(slots=True, kw_only=True, frozen=True)
class CheckerRun:
    exit_code: int | None
    lines: tuple[str, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class ToolBench:
    program: Path
    template: Path
    folder: Path

    @property
    def tools(self) -> Path:
        return self.folder.joinpath('tools')

    @property
    def log(self) -> Path:
        return self.folder.joinpath('calls.log')

    def install(self, name: str, body: str) -> None:
        self.tools.mkdir(exist_ok=True)
        path = self.tools.joinpath(name)
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "$TOOL_LOG"\n{body}\n', encoding='utf-8')
        path.chmod(0o755)

    def read_calls(self) -> list[str]:
        return self.log.read_text(encoding='utf-8').splitlines()

    async def check(self, script: Path | str, *flags: str) -> CheckerRun:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(self.program),
            str(script),
            *flags,
            stdout=asyncio.subprocess.PIPE,
            env={'PATH': str(self.tools), 'TOOL_LOG': str(self.log)},
            cwd=self.folder,
        )
        stdout, _ = await process.communicate()
        return CheckerRun(exit_code=process.returncode, lines=tuple(stdout.decode().splitlines()))


@pytest.fixture
def bench(repository_root: Path, tmp_path: Path) -> ToolBench:
    skill = repository_root.joinpath('skills', 'automate-task')
    return ToolBench(
        program=skill.joinpath('scripts', 'check_script.py'),
        template=skill.joinpath('assets', 'script.template.py'),
        folder=tmp_path,
    )


@pytest.fixture
def clean_bench(bench: ToolBench) -> ToolBench:
    bench.install('ruff', CLEAN)
    bench.install('ty', CLEAN)
    return bench


@pytest.fixture
def unfetchable_bench(bench: ToolBench) -> ToolBench:
    bench.install('uvx', UNFETCHABLE)
    return bench


@pytest.mark.integration
@pytest.mark.anyio
class TestInstalledTools:
    async def test_clean_tools_pass(self, clean_bench: ToolBench) -> None:
        run = await clean_bench.check(clean_bench.template)

        assert run.exit_code == 0
        report = '\n'.join(run.lines)
        assert report.endswith('PASS ruff: clean\nPASS ty: clean\nALL REQUIRED CHECKS PASSED')

    async def test_no_tools_runs_neither(self, clean_bench: ToolBench) -> None:
        await clean_bench.check(clean_bench.template, '--no-tools')

        assert not clean_bench.log.exists()

    async def test_the_tools_receive_the_resolved_path(self, clean_bench: ToolBench) -> None:
        script = clean_bench.folder.joinpath('generated.py')
        script.write_text('print(1)\n', encoding='utf-8')
        resolved = script.resolve()

        await clean_bench.check('generated.py')

        assert set(clean_bench.read_calls()) == {
            f'ruff check --no-fix --output-format concise {resolved}',
            f'ty check --output-format concise {resolved}',
        }

    async def test_the_checked_script_is_never_run(self, clean_bench: ToolBench) -> None:
        marker = clean_bench.folder.joinpath('ran')
        script = clean_bench.folder.joinpath('generated.py')
        script.write_text(f'open({str(marker)!r}, "w")\n', encoding='utf-8')

        await clean_bench.check(script)

        assert not marker.exists()

    async def test_a_failing_linter_reports_its_last_five_lines(self, bench: ToolBench) -> None:
        bench.install('ruff', "printf 'line %s\\n' 1 2 3 4 5 6 7\nexit 1")
        bench.install('ty', CLEAN)

        run = await bench.check(bench.template)

        assert run.exit_code == 1
        assert 'FAIL ruff: line 3 | line 4 | line 5 | line 6 | line 7' in run.lines
        assert run.lines[-1] == 'FAILED: ruff'

    async def test_stderr_is_part_of_the_report(self, bench: ToolBench) -> None:
        bench.install('ruff', 'echo out\necho err >&2\nexit 1')

        run = await bench.check(bench.template)

        assert 'FAIL ruff: out | err' in run.lines

    async def test_an_excluded_file_is_skipped(self, bench: ToolBench) -> None:
        bench.install('ruff', "echo 'warning: No Python files found' >&2\nexit 1")

        run = await bench.check(bench.template)

        assert 'SKIP ruff: file excluded by project config' in run.lines

    async def test_a_type_check_failure_is_only_a_warning(self, bench: ToolBench) -> None:
        bench.install('ruff', CLEAN)
        bench.install('ty', 'echo bad\nexit 1')

        run = await bench.check(bench.template)

        assert run.exit_code == 0
        assert 'WARN ty: advisory, inline dependencies may be unresolved: bad' in run.lines

    async def test_missing_tools_are_skipped(self, bench: ToolBench) -> None:
        run = await bench.check(bench.template)

        assert run.exit_code == 0
        skipped = {'SKIP ruff: ruff and uvx not installed', 'SKIP ty: ty and uvx not installed'}
        assert skipped - set(run.lines) == set()


@pytest.mark.integration
@pytest.mark.anyio
class TestToolsThroughUvx:
    async def test_the_pinned_versions_are_probed_then_run(self, bench: ToolBench) -> None:
        bench.install('uvx', CLEAN)
        template = bench.template.resolve()

        await bench.check(bench.template)

        assert set(bench.read_calls()) == {
            'uvx ruff@0.17.6 --version',
            f'uvx ruff@0.17.6 check --no-fix --output-format concise {template}',
            'uvx ty@1.2.0 --version',
            f'uvx ty@1.2.0 check --output-format concise {template}',
        }

    async def test_a_fetched_tool_reports_its_own_result(self, bench: ToolBench) -> None:
        bench.install('uvx', FETCHED_THEN_FAILING)

        run = await bench.check(bench.template)

        assert 'FAIL ruff: bad' in run.lines

    async def test_a_tool_uvx_cannot_fetch_is_a_tool_error(
        self, unfetchable_bench: ToolBench
    ) -> None:
        run = await unfetchable_bench.check(unfetchable_bench.template)

        assert run.exit_code == 3
        errors = {
            'ERROR ruff: uvx could not fetch ruff@0.17.6: No solution found when resolving',
            'ERROR ty: uvx could not fetch ty@1.2.0: No solution found when resolving',
        }
        assert errors - set(run.lines) == set()
        assert run.lines[-1] == 'TOOL ERROR: ruff, ty'

    async def test_a_tool_uvx_cannot_fetch_never_runs(self, unfetchable_bench: ToolBench) -> None:
        await unfetchable_bench.check(unfetchable_bench.template)

        assert set(unfetchable_bench.read_calls()) == {
            'uvx ruff@0.17.6 --version',
            'uvx ty@1.2.0 --version',
        }

    async def test_a_failed_check_outranks_a_tool_error(self, unfetchable_bench: ToolBench) -> None:
        script = unfetchable_bench.folder.joinpath('generated.py')
        script.write_text('print(1)\n', encoding='utf-8')

        run = await unfetchable_bench.check(script)

        assert run.exit_code == 1
        assert run.lines[-1] == 'FAILED: pep723, cli, dry-run, logging, main'


@pytest.mark.integration
@pytest.mark.anyio
class TestToolTimeLimit:
    async def test_a_tool_that_outlives_the_limit_is_a_tool_error(self, bench: ToolBench) -> None:
        bench.install('ruff', HANGS)
        bench.install('ty', HANGS)

        run = await bench.check(bench.template, '--tool-timeout', '0.5')

        assert run.exit_code == 3
        assert 'PASS pep723: inline metadata with requires-python' in run.lines
        report = '\n'.join(run.lines)
        assert report.endswith(
            'ERROR ruff: timed out after 0.5s\nERROR ty: timed out after 0.5s\nTOOL ERROR: ruff, ty'
        )

    async def test_a_type_checker_timeout_is_not_an_advisory(self, bench: ToolBench) -> None:
        bench.install('ruff', CLEAN)
        bench.install('ty', HANGS)

        run = await bench.check(bench.template, '--tool-timeout', '1')

        assert run.exit_code == 3
        assert 'ERROR ty: timed out after 1s' in run.lines

    async def test_a_timeout_while_fetching_is_a_tool_error(self, bench: ToolBench) -> None:
        bench.install('uvx', HANGS)

        run = await bench.check(bench.template, '--tool-timeout', '0.5')

        assert run.exit_code == 3
        assert 'ERROR ty: timed out after 0.5s' in run.lines

    async def test_processes_a_tool_started_do_not_outlive_the_limit(
        self, bench: ToolBench
    ) -> None:
        bench.install('uvx', HANGS_IN_A_CHILD)

        async with asyncio.timeout(20):
            run = await bench.check(bench.template, '--tool-timeout', '0.5')

        assert run.lines[-1] == 'TOOL ERROR: ruff, ty'

    async def test_the_default_limit_is_120_seconds(self, bench: ToolBench) -> None:
        run = await bench.check(bench.template, '--help')

        assert '(default: 120)' in ' '.join(' '.join(run.lines).split())
