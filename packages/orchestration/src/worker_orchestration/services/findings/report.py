"""The findings record as Markdown the orchestrator shows the user before asking.

Findings are grouped by file and numbered; a set-aside finding shows its reason, and
fixed findings are counted in the summary but not listed. Past
forty findings a per-rule count follows, so the user can pick whole rules. A scan adds one
line saying what the merge with the recorded findings kept, added and dropped.
"""

from collections import Counter
from dataclasses import dataclass, field
from itertools import chain, groupby
from operator import attrgetter
from typing import TYPE_CHECKING

from python_idioms.services.markdown import DOCUMENT_RENDERER

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.schemas.findings import Finding, FindingsRecord, MergedScan
    from worker_orchestration.services.findings.verification import FixVerificationReport


@dataclass(slots=True, kw_only=True, frozen=True)
class ReportOptions:
    rule_summary_threshold: int = 40


def describe_code(prefix: str, code: str) -> str:
    if not code:
        return ''

    return DOCUMENT_RENDERER.render(t'{prefix:raw}{code:code}')


def describe_finding(finding: Finding) -> str:
    rule = describe_code('', finding.rule)
    matched = describe_code(' ', finding.matched)
    write = describe_code(' → ', finding.write)
    verdict = f' (leave: {finding.reason})' if finding.is_set_aside else ''
    origin = ' (review)' if finding.source == 'review' else ''
    summary = f'L{finding.line} {rule} {finding.severity}{origin}: {finding.message}'
    return f'{finding.number}. {summary}{matched}{write}{verdict}'


def describe_file_section(path: str, findings: Sequence[Finding]) -> str:
    heading = DOCUMENT_RENDERER.render(t'## {path:code}')
    return '\n'.join(chain([heading, ''], map(describe_finding, findings)))


def describe_instruction_file(instruction_path: str, governed: Sequence[str]) -> str:
    listed = DOCUMENT_RENDERER.render(t'{instruction_path:code}')
    return f'- {listed} governs {len(governed)} file(s) in scope'


@dataclass(slots=True, kw_only=True, frozen=True)
class FindingsReport:
    record: FindingsRecord
    title: str = 'Convention findings'
    options: ReportOptions = field(default_factory=ReportOptions)

    @property
    def open_findings(self) -> list[Finding]:
        return [finding for finding in self.record.findings if finding.is_open]

    @property
    def listed_findings(self) -> list[Finding]:
        return [finding for finding in self.record.findings if not finding.is_fixed]

    def describe_summary(self) -> str:
        open_findings = self.open_findings
        error_count = sum(map(attrgetter('is_error'), open_findings))
        set_aside_count = sum(map(attrgetter('is_set_aside'), self.record.findings))
        fixed_count = sum(map(attrgetter('is_fixed'), self.record.findings))
        test_count = len(self.record.test_paths)
        source_count = len(self.record.scope) - test_count
        return (
            f'Scope: {source_count} source and {test_count} test file(s). '
            f'Open: {len(open_findings)} ({error_count} error(s)). '
            f'Set aside: {set_aside_count}. Fixed: {fixed_count}.'
        )

    def describe_file_sections(self) -> list[str]:
        ordered_findings = sorted(self.listed_findings, key=attrgetter('path', 'line'))
        file_groups = groupby(ordered_findings, key=attrgetter('path'))
        return [describe_file_section(path, list(group)) for path, group in file_groups]

    def describe_instruction_files(self) -> str:
        if not self.record.instruction_files:
            return ''

        lines = (
            describe_instruction_file(path, governed)
            for path, governed in self.record.governing_instructions
        )
        return '\n'.join(chain(['## Instruction files to judge by hand', ''], lines))

    def describe_rule_counts(self) -> str:
        if len(self.open_findings) <= self.options.rule_summary_threshold:
            return ''

        rule_counts = Counter(map(attrgetter('rule'), self.open_findings))
        lines = (f'- {rule}: {count}' for rule, count in rule_counts.most_common())
        return '\n'.join(chain(['## Open findings by rule', ''], lines))

    def render_markdown(self) -> str:
        sections = chain(
            [f'# {self.title}', self.describe_summary()],
            self.describe_file_sections(),
            [self.describe_rule_counts(), self.describe_instruction_files()],
        )
        return '\n\n'.join(filter(None, sections)) + '\n'


def describe_merge(merged: MergedScan) -> str:
    kept_count = len(merged.kept)
    added_count = len(merged.added)
    dropped_count = len(merged.dropped)
    return f'Kept: {kept_count}. Added: {added_count}. Dropped: {dropped_count}.'


def describe_finding_group(heading: str, findings: Sequence[Finding]) -> str:
    if not findings:
        return ''

    return '\n'.join(chain([f'## {heading}', ''], map(describe_finding, findings)))


def describe_verification(verification_report: FixVerificationReport) -> str:
    fixed_count = len(verification_report.fixed)
    remaining_count = len(verification_report.remaining)
    new_count = len(verification_report.introduced)
    sections = [
        '# Fix verification',
        f'Fixed: {fixed_count}. Still reported: {remaining_count}. New: {new_count}.',
        describe_finding_group('Still reported', verification_report.remaining),
        describe_finding_group('New since the scan', verification_report.introduced),
        describe_finding_group('Recheck by reading', verification_report.reread),
    ]
    return '\n\n'.join(filter(None, sections)) + '\n'
