from collections import Counter
from itertools import pairwise
from typing import TYPE_CHECKING

import msgspec
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.services.findings.verification import FixVerification
from worker_orchestration.testing.findings import create_record

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingsRecord

REPEATED_DRAFT = FindingDraft(
    source='test-idioms',
    path='tests/unit/test_a.py',
    line=1,
    rule='assert-all-any',
    severity='error',
    message='repeated in one file',
)


def create_repeated_record(count: int) -> FindingsRecord:
    return create_record([REPEATED_DRAFT] * count)


def verify_counts(recorded: int, picked: int, rescanned: int) -> FixVerification:
    record = create_repeated_record(recorded)
    picked_record = record.mark_picked(record.findings[:picked])
    return FixVerification(record=picked_record, rescanned=create_repeated_record(rescanned))


@st.composite
def repeated_counts(draw: st.DrawFn) -> tuple[int, int, int]:
    recorded = draw(st.integers(min_value=1, max_value=6))
    picked = draw(st.integers(min_value=1, max_value=recorded))
    rescanned = draw(st.integers(min_value=0, max_value=recorded))
    return recorded, picked, rescanned


class TestFixVerification:
    @pytest.mark.regression
    @given(counts=repeated_counts())
    @example(counts=(2, 1, 1)).via('one of two same-rule findings fixed')
    def test_each_removed_occurrence_counts_as_a_fix(self, *, counts: tuple[int, int, int]) -> None:
        recorded, picked, rescanned = counts
        verification_report = verify_counts(recorded, picked, rescanned).verify_fixes()
        expected_fixed = min(picked, recorded - rescanned)
        assert len(verification_report.fixed) == expected_fixed
        assert not verification_report.introduced

    @given(counts=repeated_counts())
    def test_every_picked_finding_is_fixed_or_remaining(
        self, *, counts: tuple[int, int, int]
    ) -> None:
        recorded, picked, rescanned = counts
        verification_report = verify_counts(recorded, picked, rescanned).verify_fixes()
        accounted = len(verification_report.fixed) + len(verification_report.remaining)
        assert accounted == picked

    @given(counts=repeated_counts())
    def test_verifying_again_after_marking_the_fixed_gives_the_same_counts(
        self, *, counts: tuple[int, int, int]
    ) -> None:
        verification = verify_counts(*counts)
        first = verification.verify_fixes()
        marked = verification.record.mark_fixed(finding.number for finding in first.fixed)
        again = FixVerification(record=marked, rescanned=verification.rescanned).verify_fixes()
        assert len(again.fixed) == len(first.fixed)
        assert len(again.remaining) == len(first.remaining)
        assert len(again.introduced) == len(first.introduced)

    @given(recorded=st.integers(min_value=1, max_value=6), data=st.data())
    def test_code_that_returns_after_its_fix_is_introduced_not_remaining(
        self, *, recorded: int, data: st.DataObject
    ) -> None:
        record = create_repeated_record(recorded)
        numbers = st.sampled_from(sorted(record.numbers))
        fixed = data.draw(st.sets(numbers, min_size=1))
        marked = record.mark_picked(record.findings).mark_fixed(fixed)
        verification = FixVerification(record=marked, rescanned=create_repeated_record(recorded))
        verification_report = verification.verify_fixes()
        assert len(verification_report.introduced) == len(fixed)
        remaining = {finding.number for finding in verification_report.remaining}
        assert remaining == record.numbers - fixed

    @given(count=st.integers(1, 4), source=st.sampled_from(('instructions', 'review')))
    def test_a_fixed_finding_without_a_checker_is_not_reread(
        self, *, count: int, source: str
    ) -> None:
        draft = msgspec.structs.replace(REPEATED_DRAFT, source=source)
        record = create_record([draft] * count)
        marked = record.mark_picked(record.findings).mark_fixed(record.numbers)
        verification = FixVerification(record=marked, rescanned=create_record([]))
        verification_report = verification.verify_fixes()
        assert not verification_report.reread

    @given(recorded=st.integers(min_value=1, max_value=4), extra=st.integers(1, 4))
    def test_occurrences_beyond_the_scan_are_new(self, *, recorded: int, extra: int) -> None:
        verification = verify_counts(recorded, recorded, recorded + extra)
        assert len(verification.verify_fixes().introduced) == extra

    @given(source=st.sampled_from(('instructions', 'review')), count=st.integers(1, 4))
    def test_a_finding_without_a_checker_is_reread(self, *, source: str, count: int) -> None:
        draft = msgspec.structs.replace(REPEATED_DRAFT, source=source)
        record = create_record([draft] * count)
        verification = FixVerification(
            record=record.mark_picked(record.findings), rescanned=create_record([])
        )
        verification_report = verification.verify_fixes()
        out_of_order = {
            (earlier.number, later.number)
            for earlier, later in pairwise(verification_report.reread)
            if earlier.number >= later.number
        }
        reread_numbers = Counter(finding.number for finding in verification_report.reread)
        assert reread_numbers == Counter(finding.number for finding in record.findings)
        assert not out_of_order
        assert not verification_report.fixed
        assert not verification_report.remaining
