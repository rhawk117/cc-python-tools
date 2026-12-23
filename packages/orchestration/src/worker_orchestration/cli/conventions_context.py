"""What every conventions command runs in: the checkout, the findings store and the streams."""

from dataclasses import dataclass
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING

from worker_orchestration.cli.command_line import emit_report, refuse
from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.services.findings.report import FindingsReport
from worker_orchestration.services.findings.scan import ConventionScanner

if TYPE_CHECKING:
    from collections.abc import Sequence

    from python_idioms.adapters.console import StandardIO

    from worker_orchestration.cli.command_line import ProjectCheckout
    from worker_orchestration.core.exception import OrchestrationError
    from worker_orchestration.schemas.domain_types import ExitCode, OutputFormat
    from worker_orchestration.schemas.findings import Finding
    from worker_orchestration.schemas.plans import ConventionChoice
    from worker_orchestration.stores.findings import FindingsStore

TOOL_NAME = 'conventions'


def create_empty_record() -> FindingsRecord:
    return FindingsRecord(scope=(), test_paths=frozenset(), instruction_files={})


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandContext:
    checkout: ProjectCheckout
    findings_store: FindingsStore
    output_format: OutputFormat
    std: StandardIO

    def scanner_for(self, conventions: ConventionChoice | None) -> ConventionScanner:
        return ConventionScanner(
            workspace=self.checkout.workspace,
            project=self.checkout.project,
            conventions=conventions,
        )

    def refuse(self, problem: Exception) -> ExitCode:
        return refuse(TOOL_NAME, self.std, problem)

    def load_record(self) -> FindingsRecord | OrchestrationError:
        return self.findings_store.load_record()

    def save_record(self, record: FindingsRecord) -> None:
        self.findings_store.save_record(record)

    def emit_record(self, record: FindingsRecord) -> ExitCode:
        return emit_report(self.std, self.output_format, FindingsReport(record=record))

    def find_missing_paths(self, record: FindingsRecord) -> frozenset[str]:
        recorded_paths = frozenset(
            chain(
                record.scope,
                record.test_paths,
                record.instruction_files,
                chain.from_iterable(record.instruction_files.values()),
                map(attrgetter('path'), record.findings),
            )
        )
        root = self.checkout.workspace.root
        return frozenset(path for path in recorded_paths if not root.joinpath(path).is_file())

    def select_test_paths(self, findings: Sequence[Finding]) -> frozenset[str]:
        root = self.checkout.workspace.root
        python_scope = self.checkout.python_scope
        return frozenset(
            finding.path
            for finding in findings
            if root.joinpath(finding.path).is_relative_to(root)
            and python_scope.is_test_file(root.joinpath(finding.path))
        )

    def read_test_sources(self, paths: Sequence[str]) -> dict[str, str]:
        source_paths = map(self.checkout.workspace.root.joinpath, paths)
        return {
            relative: source_path.read_text('utf-8')
            for relative, source_path in zip(paths, source_paths, strict=True)
            if source_path.is_file()
        }
