from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.testing.findings import (
    create_record,
    finding_drafts,
    findings_records,
)

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingDraft, FindingsRecord


class TestFindingsRecord:
    @given(drafts=st.lists(finding_drafts, min_size=1, max_size=20))
    def test_numbers_run_from_one_in_draft_order(self, *, drafts: list[FindingDraft]) -> None:
        record = create_record(drafts)
        numbers = {finding.number for finding in record.findings}
        assert numbers == set(range(1, len(drafts) + 1))

    @given(record=findings_records(), draft=finding_drafts)
    def test_an_added_finding_takes_a_fresh_number(
        self, *, record: FindingsRecord, draft: FindingDraft
    ) -> None:
        updated = record.add_draft(draft)
        assert updated.numbers.difference(record.numbers) == {max(record.numbers) + 1}

    @given(record=findings_records(), data=st.data())
    def test_setting_aside_touches_only_the_named_findings(
        self, *, record: FindingsRecord, data: st.DataObject
    ) -> None:
        named = data.draw(st.sets(st.sampled_from(sorted(record.numbers))))
        updated = record.set_aside(named, 'not this time')
        changed = {
            before.number
            for before, after in zip(record.findings, updated.findings, strict=True)
            if before != after
        }
        assert changed.issubset(named)

    @given(record=findings_records(), data=st.data())
    def test_marking_fixed_changes_only_the_named_findings(
        self, *, record: FindingsRecord, data: st.DataObject
    ) -> None:
        named = data.draw(st.sets(st.sampled_from(sorted(record.numbers))))
        updated = record.mark_fixed(named)
        changed = {
            before.number
            for before, after in zip(record.findings, updated.findings, strict=True)
            if before != after
        }
        judged = {
            (item.number, item.verdict, item.reason)
            for item in updated.findings
            if item.number in named
        }
        assert changed == named
        assert judged == {(number, 'fixed', '') for number in named}

    @given(record=findings_records())
    def test_unknown_numbers_are_reported(self, *, record: FindingsRecord) -> None:
        unknown = max(record.numbers) + 1
        problem = record.get_unknown_numbers_problem([unknown])
        assert problem is not None
