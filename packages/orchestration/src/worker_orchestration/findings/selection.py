"""Which findings a pick expression names.

An expression is comma- or space-separated terms: `all` (every open finding), `errors`
(open error-level findings), a number, a range such as `3-7`, or a rule name. Numbers
and ranges pick a finding even when it was set aside; rules, `all` and `errors` pick
open findings only.
"""

from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING, Self

from worker_orchestration.errors import OrchestrationError

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from worker_orchestration.findings.domain import Finding, FindingsRecord

PICK_ALL = 'all'
PICK_ERRORS = 'errors'


class UnknownPickError(OrchestrationError):
    def __init__(self, *, terms: Iterable[str]) -> None:
        self.terms = tuple(sorted(terms))
        listed = ', '.join(self.terms)
        super().__init__(f'no finding has the number or rule: {listed}')


class EmptyPickError(OrchestrationError):
    def __init__(self, *, expression: str) -> None:
        self.expression = expression
        super().__init__(f'{expression!r} picks no finding')


def is_number_term(term: str) -> bool:
    start, separator, end = term.partition('-')
    return start.isdigit() and (end.isdigit() or not separator)


def expand_number_term(term: str) -> range:
    start, _, end = term.partition('-')
    return range(int(start), int(end or start) + 1)


@dataclass(slots=True, kw_only=True, frozen=True)
class FindingSelection:
    expression: str
    numbers: frozenset[int]
    rules: frozenset[str]
    picks_all: bool
    picks_errors: bool

    @classmethod
    def parse(cls, expression: str) -> Self:
        terms = expression.replace(',', ' ').split()
        number_terms = list(filter(is_number_term, terms))
        keywords = {PICK_ALL, PICK_ERRORS}
        return cls(
            expression=expression,
            numbers=frozenset(chain.from_iterable(map(expand_number_term, number_terms))),
            rules=frozenset(set(terms).difference(number_terms, keywords)),
            picks_all=PICK_ALL in terms,
            picks_errors=PICK_ERRORS in terms,
        )

    def includes(self, finding: Finding) -> bool:
        if finding.number in self.numbers:
            return True

        if not finding.is_open:
            return False

        picked_by_kind = self.picks_all or (self.picks_errors and finding.is_error)
        return picked_by_kind or finding.rule in self.rules

    def get_unknown_terms_problem(self, record: FindingsRecord) -> UnknownPickError | None:
        unknown_numbers = map(str, self.numbers.difference(record.numbers))
        unknown_rules = self.rules.difference(record.rules)
        unknown_terms = set(chain(unknown_numbers, unknown_rules))
        if unknown_terms:
            return UnknownPickError(terms=unknown_terms)

        return None

    def select_findings(
        self, record: FindingsRecord
    ) -> Sequence[Finding] | UnknownPickError | EmptyPickError:
        if problem := self.get_unknown_terms_problem(record):
            return problem

        selected = [finding for finding in record.findings if self.includes(finding)]
        return selected or EmptyPickError(expression=self.expression)
