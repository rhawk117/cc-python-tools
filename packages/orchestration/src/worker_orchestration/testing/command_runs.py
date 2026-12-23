"""Test support for the command smoke tests: run a command and read what it wrote.

Imported by the conventions and worker-plan smoke tests.
"""

import io
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import msgspec
from python_idioms.adapters.console import StandardIO
from test_harness.testing.repositories import SampleRepository

from worker_orchestration.cli.conventions import main as run_conventions_main
from worker_orchestration.cli.worker_plan import main as run_worker_plan_main
from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.schemas.plans import PlannedWork

if TYPE_CHECKING:
    from pathlib import Path

ORDERED_PLAN = """\
goal: Split the uploads module.
slices:
  - name: add-policy
    agent: pip-squeak
    files: [src/demo/policy.py]
    behavior: UploadPolicy reports oversized uploads.
    done_when: uv run pytest -q tests/unit/demo passes
  - name: use-policy
    agent: pip-squeak
    files: [src/demo/urls.py]
    behavior: take_last consults UploadPolicy.
    done_when: uv run pytest -q tests/unit/demo passes
    after: [add-policy]
"""


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandResult:
    exit_code: int
    output: str
    error: str


@dataclass(slots=True, kw_only=True, frozen=True)
class CapturedStreams:
    stdout: io.StringIO = field(default_factory=io.StringIO)
    stderr: io.StringIO = field(default_factory=io.StringIO)

    @property
    def std(self) -> StandardIO:
        return StandardIO(stdout=self.stdout, stderr=self.stderr)

    def create_result(self, exit_code: int) -> CommandResult:
        return CommandResult(
            exit_code=exit_code, output=self.stdout.getvalue(), error=self.stderr.getvalue()
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class ConventionsHarness:
    root: Path

    @property
    def record_path(self) -> Path:
        return self.root.joinpath('.python-agent-tools', 'findings.json')

    def run_command(self, *arguments: str) -> CommandResult:
        streams = CapturedStreams()
        exit_code = run_conventions_main([*arguments, '--root', str(self.root)], std=streams.std)
        return streams.create_result(exit_code)

    def add_finding(self, *arguments: str) -> CommandResult:
        location = ('--path', 'src/demo/urls.py', '--line', '2')
        return self.run_command(
            'add', *location, '--rule', 'feature-envy', '--message', 'judged', *arguments
        )

    def read_record(self) -> FindingsRecord:
        return msgspec.json.decode(self.record_path.read_bytes(), type=FindingsRecord)

    def read_plan(self) -> PlannedWork:
        plan_path = self.root.joinpath('.python-agent-tools', 'plan.yaml')
        return msgspec.yaml.decode(plan_path.read_bytes(), type=PlannedWork)


def run_worker_plan(root: Path, *arguments: str) -> CommandResult:
    streams = CapturedStreams()
    exit_code = run_worker_plan_main([*arguments, '--root', str(root)], std=streams.std)
    return streams.create_result(exit_code)


@dataclass(slots=True, kw_only=True, frozen=True)
class WorkerPlanHarness:
    sample: SampleRepository
    root: Path

    def write_plan(self, plan_text: str) -> None:
        plan_path = self.root.joinpath('.python-agent-tools', 'plan.yaml')
        plan_path.parent.mkdir(exist_ok=True)
        plan_path.write_text(plan_text, encoding='utf-8')

    def run_command(self, *arguments: str) -> CommandResult:
        return run_worker_plan(self.root, *arguments)


def create_worker_plan_harness(folder: Path) -> WorkerPlanHarness:
    sample = SampleRepository.create(folder)
    sample.commit_files('initial import', {'src/demo/urls.py': 'URLS = ()\n'})
    return WorkerPlanHarness(sample=sample, root=sample.root)
