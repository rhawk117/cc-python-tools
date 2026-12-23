"""Runs the selected rules over the suite's files and collects what they find."""

from collections import Counter
from dataclasses import dataclass
from operator import attrgetter
from typing import TYPE_CHECKING, Self

import msgspec

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

    from python_idioms.schemas.rules import Severity

    from test_harness.services.idioms.catalog import SuiteRule
    from test_harness.services.idioms.matchers.base import Match
    from test_harness.services.idioms.source import ParsedModule, SourceLoader


@dataclass(slots=True, kw_only=True, frozen=True)
class Finding:
    path: str
    line: int
    column: int
    rule_id: str
    severity: Severity
    message: str
    idiom: str
    docs: str = ''

    @classmethod
    def of(cls, rule: SuiteRule, module: ParsedModule, match: Match) -> Self:
        message = f'{rule.intent} ({match.detail})' if match.detail else rule.intent
        return cls(
            path=module.relative.as_posix(),
            line=match.line,
            column=match.column,
            rule_id=rule.name,
            severity=rule.severity,
            message=message,
            idiom=rule.write,
            docs=rule.docs,
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class CheckReport:
    findings: tuple[Finding, ...]
    unparsable: tuple[str, ...] = ()

    @property
    def has_errors(self) -> bool:
        return any(finding.severity == 'error' for finding in self.findings)

    @property
    def rule_ids(self) -> frozenset[str]:
        return frozenset(finding.rule_id for finding in self.findings)

    def render_json(self) -> str:
        return msgspec.json.encode(self).decode()

    def render_text(self) -> str:
        counts = Counter(finding.severity for finding in self.findings)
        summary = f'{counts["error"]} error(s), {counts["warning"]} warning(s)'
        return '\n'.join([*self.iter_text_lines(), summary])

    def iter_text_lines(self) -> Iterator[str]:
        for finding in sorted(self.findings, key=attrgetter('path', 'line', 'column')):
            yield (
                f'{finding.path}:{finding.line}:{finding.column}: '
                f'{finding.severity} [{finding.rule_id}] {finding.message}'
            )
            yield f'\tidiom: {finding.idiom}'
        yield from (f'not parsed (syntax error): {path}' for path in self.unparsable)


@dataclass(slots=True, kw_only=True, frozen=True)
class IdiomChecker:
    rules: tuple[SuiteRule, ...]
    loader: SourceLoader

    def check(self, files: Iterable[Path]) -> CheckReport:
        loaded = {path: self.loader.load(path) for path in files}
        modules = [module for module in loaded.values() if module]
        unparsable = tuple(str(path) for path, module in loaded.items() if module is None)
        findings = tuple(finding for module in modules for finding in self.scan(module))
        return CheckReport(findings=findings, unparsable=unparsable)

    def scan(self, module: ParsedModule) -> Iterator[Finding]:
        for rule in self.rules:
            yield from (
                Finding.of(rule, module, match) for match in rule.match.find_matches(module)
            )
