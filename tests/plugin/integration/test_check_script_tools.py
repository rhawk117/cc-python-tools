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


@pytest.fixture
def generated_script(bench: ToolBench) -> Path:
    script = bench.folder.joinpath('generated.py')
    script.write_text('print(1)\n', encoding='utf-8')
    return script.resolve()


@dataclass(slots=True, kw_only=True, frozen=True)
class MarkingScript:
    path: Path
    marker: Path


@pytest.mark.integration
@pytest.mark.anyio
class TestInstalledTools:
    @pytest.fixture
    def marking_script(self, bench: ToolBench) -> MarkingScript:
        marker = bench.folder.joinpath('ran')
        script = bench.folder.joinpath('generated.py')
        script.write_text(f'open({str(marker)!r}, "w")\n', encoding='utf-8')
        return MarkingScript(path=script, marker=marker)

    async def test_clean_tools_pass(self, clean_bench: ToolBench) -> None:
        run = await clean_bench.check(clean_bench.template)

        assert run.exit_code == 0
        report = '\n'.join(run.lines)
        assert report.endswith('PASS ruff: clean\nPASS ty: clean\nALL REQUIRED CHECKS PASSED')

    async def test_no_tools_runs_neither(self, clean_bench: ToolBench) -> None:
        await clean_bench.check(clean_bench.template, '--no-tools')

        assert not clean_bench.log.exists()

    async def test_the_tools_receive_the_resolved_path(
        self, clean_bench: ToolBench, generated_script: Path
    ) -> None:
        await clean_bench.check(generated_script.name)

        assert set(clean_bench.read_calls()) == {
            f'ruff check --no-fix --output-format concise {generated_script}',
            f'ty check --output-format concise {generated_script}',
        }

    async def test_the_checked_script_is_never_run(
        self, clean_bench: ToolBench, marking_script: MarkingScript
    ) -> None:
        await clean_bench.check(marking_script.path)

        assert not marking_script.marker.exists()

    async def test_missing_tools_are_skipped(self, bench: ToolBench) -> None:
        run = await bench.check(bench.template)

        assert run.exit_code == 0
        skipped = {'SKIP ruff: ruff and uvx not installed', 'SKIP ty: ty and uvx not installed'}
        assert skipped - set(run.lines) == set()


@pytest.mark.integration
@pytest.mark.anyio
class TestInstalledToolResults:
    @pytest.fixture
    def seven_line_linter_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('ruff', "printf 'line %s\\n' 1 2 3 4 5 6 7\nexit 1")
        bench.install('ty', CLEAN)
        return bench

    @pytest.fixture
    def stderr_linter_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('ruff', 'echo out\necho err >&2\nexit 1')
        return bench

    @pytest.fixture
    def excluding_linter_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('ruff', "echo 'warning: No Python files found' >&2\nexit 1")
        return bench

    @pytest.fixture
    def failing_type_checker_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('ruff', CLEAN)
        bench.install('ty', 'echo bad\nexit 1')
        return bench

    async def test_a_failing_linter_reports_its_last_five_lines(
        self, seven_line_linter_bench: ToolBench
    ) -> None:
        run = await seven_line_linter_bench.check(seven_line_linter_bench.template)

        assert run.exit_code == 1
        assert 'FAIL ruff: line 3 | line 4 | line 5 | line 6 | line 7' in run.lines
        assert run.lines[-1] == 'FAILED: ruff'

    async def test_stderr_is_part_of_the_report(self, stderr_linter_bench: ToolBench) -> None:
        run = await stderr_linter_bench.check(stderr_linter_bench.template)

        assert 'FAIL ruff: out | err' in run.lines

    async def test_an_excluded_file_is_skipped(self, excluding_linter_bench: ToolBench) -> None:
        run = await excluding_linter_bench.check(excluding_linter_bench.template)

        assert 'SKIP ruff: file excluded by project config' in run.lines

    async def test_a_type_check_failure_is_only_a_warning(
        self, failing_type_checker_bench: ToolBench
    ) -> None:
        run = await failing_type_checker_bench.check(failing_type_checker_bench.template)

        assert run.exit_code == 0
        assert 'WARN ty: advisory, inline dependencies may be unresolved: bad' in run.lines


@pytest.mark.integration
@pytest.mark.anyio
class TestToolsThroughUvx:
    @pytest.fixture
    def clean_uvx_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('uvx', CLEAN)
        return bench

    @pytest.fixture
    def failing_uvx_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('uvx', FETCHED_THEN_FAILING)
        return bench

    async def test_the_pinned_versions_are_probed_then_run(
        self, clean_uvx_bench: ToolBench
    ) -> None:
        template = clean_uvx_bench.template.resolve()

        await clean_uvx_bench.check(clean_uvx_bench.template)

        assert set(clean_uvx_bench.read_calls()) == {
            'uvx ruff@0.17.6 --version',
            f'uvx ruff@0.17.6 check --no-fix --output-format concise {template}',
            'uvx ty@1.2.0 --version',
            f'uvx ty@1.2.0 check --output-format concise {template}',
        }

    async def test_a_fetched_tool_reports_its_own_result(
        self, failing_uvx_bench: ToolBench
    ) -> None:
        run = await failing_uvx_bench.check(failing_uvx_bench.template)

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

    async def test_a_failed_check_outranks_a_tool_error(
        self, unfetchable_bench: ToolBench, generated_script: Path
    ) -> None:
        run = await unfetchable_bench.check(generated_script)

        assert run.exit_code == 1
        assert run.lines[-1] == 'FAILED: pep723, cli, dry-run, logging, main'


@pytest.mark.integration
@pytest.mark.anyio
class TestToolTimeLimit:
    @pytest.fixture
    def hanging_tools_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('ruff', HANGS)
        bench.install('ty', HANGS)
        return bench

    @pytest.fixture
    def hanging_type_checker_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('ruff', CLEAN)
        bench.install('ty', HANGS)
        return bench

    @pytest.fixture
    def hanging_uvx_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('uvx', HANGS)
        return bench

    @pytest.fixture
    def child_hanging_uvx_bench(self, bench: ToolBench) -> ToolBench:
        bench.install('uvx', HANGS_IN_A_CHILD)
        return bench

    async def test_a_tool_that_outlives_the_limit_is_a_tool_error(
        self, hanging_tools_bench: ToolBench
    ) -> None:
        run = await hanging_tools_bench.check(hanging_tools_bench.template, '--tool-timeout', '0.5')

        assert run.exit_code == 3
        assert 'PASS pep723: inline metadata with requires-python' in run.lines
        report = '\n'.join(run.lines)
        assert report.endswith(
            'ERROR ruff: timed out after 0.5s\nERROR ty: timed out after 0.5s\nTOOL ERROR: ruff, ty'
        )

    async def test_a_type_checker_timeout_is_not_an_advisory(
        self, hanging_type_checker_bench: ToolBench
    ) -> None:
        run = await hanging_type_checker_bench.check(
            hanging_type_checker_bench.template, '--tool-timeout', '1'
        )

        assert run.exit_code == 3
        assert 'ERROR ty: timed out after 1s' in run.lines

    async def test_a_timeout_while_fetching_is_a_tool_error(
        self, hanging_uvx_bench: ToolBench
    ) -> None:
        run = await hanging_uvx_bench.check(hanging_uvx_bench.template, '--tool-timeout', '0.5')

        assert run.exit_code == 3
        assert 'ERROR ty: timed out after 0.5s' in run.lines

    async def test_processes_a_tool_started_do_not_outlive_the_limit(
        self, child_hanging_uvx_bench: ToolBench
    ) -> None:
        async with asyncio.timeout(20):
            run = await child_hanging_uvx_bench.check(
                child_hanging_uvx_bench.template, '--tool-timeout', '0.5'
            )

        assert run.lines[-1] == 'TOOL ERROR: ruff, ty'

    async def test_the_default_limit_is_120_seconds(self, bench: ToolBench) -> None:
        run = await bench.check(bench.template, '--help')

        assert '(default: 120)' in ' '.join(' '.join(run.lines).split())
