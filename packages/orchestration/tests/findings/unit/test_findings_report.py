import re
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.services.findings.report import FindingsReport
from worker_orchestration.testing.findings import findings_records

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingsRecord


@st.composite
def partly_fixed_records(draw: st.DrawFn) -> FindingsRecord:
    record = draw(findings_records())
    return record.mark_fixed(draw(st.sets(st.sampled_from(sorted(record.numbers)))))


class TestFindingsReport:
    @given(record=partly_fixed_records())
    def test_open_set_aside_and_fixed_counts_cover_every_finding(
        self, *, record: FindingsRecord
    ) -> None:
        summary = FindingsReport(record=record).describe_summary()
        pattern = r'Open: (\d+) .*Set aside: (\d+)\. Fixed: (\d+)\.'
        [counted] = re.findall(pattern, summary)
        open_count, set_aside_count, fixed_count = map(int, counted)
        assert open_count == sum(item.is_open for item in record.findings)
        assert set_aside_count == sum(item.is_set_aside for item in record.findings)
        assert fixed_count == sum(item.is_fixed for item in record.findings)
        assert open_count + set_aside_count + fixed_count == len(record.findings)

    @given(record=partly_fixed_records())
    def test_exactly_the_findings_not_fixed_are_listed(self, *, record: FindingsRecord) -> None:
        markdown = FindingsReport(record=record).render_markdown()
        listed = {int(number) for number in re.findall(r'^(\d+)\. ', markdown, re.MULTILINE)}
        assert listed == {item.number for item in record.findings if not item.is_fixed}
