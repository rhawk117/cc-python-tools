from itertools import chain
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.core.exception import EmptyPickError, UnknownPickError
from worker_orchestration.services.findings.selection import FindingSelection
from worker_orchestration.testing.findings import findings_records

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingsRecord


def list_terms(record: FindingsRecord) -> list[str]:
    numbers = [str(number) for number in sorted(record.numbers)]
    every_range = f'1-{max(record.numbers)}'
    return ['all', 'errors', every_range, *numbers, *sorted(record.rules)]


def list_terms_naming_only_fixed(record: FindingsRecord) -> list[str]:
    fixed = [str(item.number) for item in record.findings if item.is_fixed]
    unfixed_rules = {item.rule for item in record.findings if not item.is_fixed}
    keywords = [] if unfixed_rules else ['all', 'errors']
    return list(chain(fixed, sorted(record.rules - unfixed_rules), keywords))


def pick_numbers(record: FindingsRecord, expression: str) -> frozenset[int]:
    picked = FindingSelection.parse(expression).select_findings(record)
    if isinstance(picked, Exception):
        return frozenset()

    return frozenset(finding.number for finding in picked)


class TestFindingSelection:
    @given(record=findings_records())
    def test_all_picks_every_open_finding(self, *, record: FindingsRecord) -> None:
        open_numbers = {finding.number for finding in record.findings if finding.is_open}
        assert pick_numbers(record, 'all') == open_numbers

    @given(record=findings_records())
    def test_errors_picks_every_open_error(self, *, record: FindingsRecord) -> None:
        open_errors = {
            finding.number for finding in record.findings if finding.is_open and finding.is_error
        }
        assert pick_numbers(record, 'errors') == open_errors

    @given(record=findings_records(), data=st.data())
    def test_a_number_picks_its_finding_even_when_set_aside(
        self, *, record: FindingsRecord, data: st.DataObject
    ) -> None:
        number = data.draw(st.sampled_from(sorted(record.numbers)))
        assert pick_numbers(record, str(number)) == {number}

    @given(record=findings_records())
    def test_a_range_picks_every_number_in_it(self, *, record: FindingsRecord) -> None:
        highest = max(record.numbers)
        assert pick_numbers(record, f'1-{highest}') == record.numbers

    @given(record=findings_records())
    def test_an_unknown_number_is_refused(self, *, record: FindingsRecord) -> None:
        unknown = max(record.numbers) + 1
        picked = FindingSelection.parse(f'1, {unknown}').select_findings(record)
        assert isinstance(picked, UnknownPickError)

    @given(record=findings_records(), data=st.data())
    def test_a_rule_picks_its_open_findings(
        self, *, record: FindingsRecord, data: st.DataObject
    ) -> None:
        rule = data.draw(st.sampled_from(sorted(record.rules)))
        expected = {
            finding.number
            for finding in record.findings
            if finding.rule == rule and finding.is_open
        }
        assert pick_numbers(record, rule) == expected

    @given(record=findings_records(), data=st.data())
    def test_no_expression_picks_a_fixed_finding(
        self, *, record: FindingsRecord, data: st.DataObject
    ) -> None:
        fixed = data.draw(st.sets(st.sampled_from(sorted(record.numbers)), min_size=1))
        marked = record.mark_fixed(fixed)
        terms = data.draw(st.lists(st.sampled_from(list_terms(marked)), min_size=1, max_size=4))
        assert pick_numbers(marked, ' '.join(terms)).isdisjoint(fixed)

    @given(record=findings_records(), data=st.data())
    def test_a_pick_naming_only_fixed_findings_is_empty(
        self, *, record: FindingsRecord, data: st.DataObject
    ) -> None:
        numbers = st.sampled_from(sorted(record.numbers))
        marked = record.mark_fixed(data.draw(st.sets(numbers, min_size=1)))
        named = st.sampled_from(list_terms_naming_only_fixed(marked))
        expression = ', '.join(data.draw(st.lists(named, min_size=1, max_size=4)))
        picked = FindingSelection.parse(expression).select_findings(marked)
        assert isinstance(picked, EmptyPickError)
