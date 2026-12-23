"""The text of a slice's behavior, done check and finding lines.

A slice is done when the checkers rerun clean, when a new read confirms the change, or
both, following the sources of its findings.
"""

from collections import Counter
from dataclasses import asdict, dataclass
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING

from worker_orchestration.services.findings.verification import is_checker_finding

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.schemas.findings import Finding

SOURCE_BEHAVIOR = 'Fix the findings listed here without changing what the code does.'
TEST_BEHAVIOR = (
    'Rewrite the tests so the findings listed here are gone and every claim the old '
    'tests made still holds.'
)


@dataclass(slots=True, kw_only=True, frozen=True)
class DoneWording:
    files: str
    them: str
    checkers: str


@dataclass(slots=True, kw_only=True, frozen=True)
class DoneCriteria:
    checked: str
    reread: str
    mixed: str

    def select_template(self, findings: Sequence[Finding]) -> str:
        checker_flags = set(map(is_checker_finding, findings))
        if checker_flags == {True}:
            return self.checked

        if checker_flags == {False}:
            return self.reread

        return self.mixed

    def describe(self, findings: Sequence[Finding], *, file_count: int) -> str:
        sources = set(map(attrgetter('source'), findings))
        has_idiom_findings = 'python-idioms' in sources
        wording = DoneWording(
            files='these files' if file_count > 1 else 'this file',
            them='them' if file_count > 1 else 'it',
            checkers=(
                'test-harness check and idiom-check' if has_idiom_findings else 'test-harness check'
            ),
        )
        return self.select_template(findings).format_map(asdict(wording))


SOURCE_DONE_CRITERIA = DoneCriteria(
    checked=(
        'The findings listed here no longer appear when the checkers rerun on {files}, '
        'and the tests that cover {them} pass.'
    ),
    reread=(
        'A new read of {files} confirms the change for each finding listed here, '
        'and the tests that cover {them} pass.'
    ),
    mixed=(
        'The checker findings listed here no longer appear when the checkers rerun on '
        '{files}, a new read confirms the change for the instruction and review findings, '
        'and the tests that cover {them} pass.'
    ),
)
TEST_DONE_CRITERIA = DoneCriteria(
    checked='The findings listed here no longer appear in {checkers}, and the tests pass.',
    reread=(
        'A new read of {files} confirms the change for each finding listed here, '
        'and the tests pass.'
    ),
    mixed=(
        'The checker findings listed here no longer appear in {checkers}, '
        'a new read confirms the change for the instruction and review findings, '
        'and the tests pass.'
    ),
)


def describe_fix(finding: Finding) -> str:
    matched = f'; matched: {finding.matched}' if finding.matched else ''
    replacement = f' -> {finding.write}' if finding.write else ''
    reference = f' ({finding.docs})' if finding.docs else ''
    location = f'{finding.path}:{finding.line}'
    return f'{location} {finding.rule}: {finding.message}{matched}{replacement}{reference}'


def describe_rule(rule: str, count: int, findings: Sequence[Finding]) -> str:
    messages = {finding.message for finding in findings if finding.rule == rule}
    asked = '; '.join(sorted(messages))
    return f'- {rule} ({count}): {asked}'


def describe_behavior(lead: str, findings: Sequence[Finding]) -> str:
    rule_counts = Counter(map(attrgetter('rule'), findings))
    rule_lines = (
        describe_rule(rule, count, findings) for rule, count in sorted(rule_counts.items())
    )
    return '\n'.join(chain([lead], rule_lines))
