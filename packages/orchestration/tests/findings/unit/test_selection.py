from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.core.exception import UnknownPickError
from worker_orchestration.services.findings.selection import FindingSelection
from worker_orchestration.testing.findings import findings_records

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingsRecord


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
