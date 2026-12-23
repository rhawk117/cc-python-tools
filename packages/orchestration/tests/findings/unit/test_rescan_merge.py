from collections import Counter
from typing import TYPE_CHECKING

import msgspec
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule
from worker_orchestration.services.findings.merging import RescanMerge
from worker_orchestration.testing.findings import (
    agreeing_rescans,
    checker_drafts,
    checker_sources,
    create_choice_merge,
    create_copies,
    create_copy_rescan,
    create_draft,
    create_record,
    describe,
    identify,
    indistinct_rescans,
    judge_findings,
    judged_records,
    map_places,
    move_copies,
    overlapping_rescans,
    place_occurrences,
    reader_drafts,
    reader_sources,
    reasons,
    rescans,
    scan_paths,
)

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingDraft, FindingsRecord
    from worker_orchestration.schemas.plans import ConventionChoice


class TestRescanMerge:
    @given(previous=judged_records(), data=st.data())
    def test_moved_code_keeps_each_occurrence_judged_as_it_was(
        self, *, previous: FindingsRecord, data: st.DataObject
    ) -> None:
        moved = move_copies(previous.findings, data)
        drafts = [create_draft(finding, line) for finding, line in moved]
        rescanned = msgspec.structs.replace(create_record(drafts), scope=scan_paths)
        merge = RescanMerge(previous=previous, rescanned=rescanned, missing_paths=frozenset())
        merged = merge.merge_records().record
        expected = {item.number: (line, item.verdict, item.reason) for item, line in moved}
        assert map_places(merged.findings) == expected

    @given(merge=rescans())
    def test_instruction_and_review_findings_survive(self, *, merge: RescanMerge) -> None:
        findings = merge.merge_records().record.findings
        lost = [
            finding
            for finding in merge.previous.findings
            if finding.source in reader_sources and finding not in findings
        ]
        assert lost == []

    @given(merge=rescans())
    def test_unscanned_findings_stay_while_their_file_exists(self, *, merge: RescanMerge) -> None:
        findings = merge.merge_records().record.findings
        lost = [
            finding
            for finding in merge.previous.findings
            if finding.path not in (*merge.rescanned.scope, *merge.missing_paths)
            and finding not in findings
        ]
        assert lost == []

    @given(merge=rescans())
    def test_findings_of_a_deleted_file_are_dropped(self, *, merge: RescanMerge) -> None:
        dropped = merge.merge_records().dropped
        gone = {
            finding.number
            for finding in merge.previous.findings
            if finding.source in checker_sources and finding.path in merge.missing_paths
        }
        assert gone.difference(dropped) == set()

    @given(merge=rescans())
    def test_the_record_holds_each_rescanned_and_retained_finding_once(
        self, *, merge: RescanMerge
    ) -> None:
        retained = [
            finding
            for finding in merge.previous.findings
            if finding.source in reader_sources
            or finding.path not in (*merge.rescanned.scope, *merge.missing_paths)
        ]
        merged = merge.merge_records().record
        expected = Counter(map(describe, [*retained, *merge.rescanned.findings]))
        assert Counter(map(describe, merged.findings)) == expected

    @given(merge=rescans())
    def test_kept_added_and_dropped_partition_the_numbers(self, *, merge: RescanMerge) -> None:
        scan = merge.merge_records()
        merged_numbers = [finding.number for finding in scan.record.findings]
        assert Counter([*scan.kept, *scan.added]) == Counter(merged_numbers)
        assert Counter([*scan.kept, *scan.dropped]) == Counter(merge.previous.numbers)
        assert merge.previous.numbers.isdisjoint(scan.added)

    @given(merge=rescans())
    def test_no_number_given_so_far_is_free_again(self, *, merge: RescanMerge) -> None:
        scan = merge.merge_records()
        highest = max(merge.previous.last_number, *merge.previous.numbers, *scan.added, 0)
        assert scan.record.last_number == highest

    @given(merge=rescans())
    def test_picked_keeps_exactly_the_findings_not_dropped(self, *, merge: RescanMerge) -> None:
        scan = merge.merge_records()
        assert set(scan.record.picked) == set(merge.previous.picked).difference(scan.dropped)

    @given(merge=rescans())
    def test_paths_are_united_without_the_missing_ones(self, *, merge: RescanMerge) -> None:
        record = merge.merge_records().record
        previous, rescanned, missing = merge.previous, merge.rescanned, merge.missing_paths
        assert set(record.scope) == {*previous.scope, *rescanned.scope} - missing
        assert record.test_paths == (previous.test_paths | rescanned.test_paths) - missing
        named = {*previous.instruction_files, *rescanned.instruction_files}
        united = {
            name: {
                *previous.instruction_files.get(name, ()),
                *rescanned.instruction_files.get(name, ()),
            }
            for name in named
        }
        governed = {name: paths - missing for name, paths in united.items() if paths - missing}
        assert {name: set(paths) for name, paths in record.instruction_files.items()} == governed


class TestCopies:
    """Findings that share source, file, rule and matched code."""

    @pytest.mark.regression
    @given(
        lines=st.lists(st.integers(min_value=1, max_value=40), min_size=2, max_size=5, unique=True),
        shift=st.integers(min_value=1, max_value=40),
    )
    @example(lines=[10, 20], shift=10).via('regression: shift by the distance between copies')
    def test_a_shift_keeps_each_copy_judged_as_it_was(
        self, *, lines: list[int], shift: int
    ) -> None:
        judged = [('leave', f'reason for line {line}') for line in lines]
        previous = judge_findings(create_copies(lines), judged)
        merge = create_copy_rescan(previous, [line + shift for line in lines])
        expected = {
            item.number: (item.line + shift, item.verdict, item.reason)
            for item in previous.findings
        }
        assert map_places(merge.merge_records().record.findings) == expected

    @given(merge=indistinct_rescans())
    def test_copies_that_cannot_be_told_apart_come_back_without_a_verdict(
        self, *, merge: RescanMerge
    ) -> None:
        scan = merge.merge_records()
        judged = {(finding.verdict, finding.reason) for finding in scan.record.findings}
        assert judged == {('open', '')}
        assert set(scan.dropped) == merge.previous.numbers

    @given(merge=agreeing_rescans())
    def test_copies_under_one_judgment_keep_it_in_line_order(self, *, merge: RescanMerge) -> None:
        old = sorted(merge.previous.findings, key=lambda finding: finding.line)
        new = sorted(merge.rescanned.findings, key=lambda finding: finding.line)
        expected = {
            before.number: (after.line, before.verdict, before.reason)
            for before, after in zip(old, new, strict=False)
        }
        merged = merge.merge_records().record
        kept = {item.number: (item.line, item.verdict, item.reason) for item in merged.findings}
        assert kept == expected

    @given(merge=overlapping_rescans())
    def test_a_resized_group_pairs_a_copy_on_its_old_line_first(
        self, *, merge: RescanMerge
    ) -> None:
        rescanned_lines = {finding.line for finding in merge.rescanned.findings}
        unmoved = {
            (finding.number, finding.line, finding.reason)
            for finding in merge.previous.findings
            if finding.line in rescanned_lines
        }
        merged = merge.merge_records().record
        found = {(item.number, item.line, item.reason) for item in merged.findings}
        assert unmoved.difference(found) == set()


class TestConventionsChoice:
    conventions = st.sampled_from((None, 'project', 'plugin', 'plugin-where-silent'))

    @given(recorded=conventions, requested=conventions)
    def test_only_two_different_choices_are_refused(
        self, *, recorded: ConventionChoice | None, requested: ConventionChoice | None
    ) -> None:
        merge = create_choice_merge(recorded, requested)
        refused = merge.get_conventions_problem() is not None
        assert refused == (len({recorded, requested} - {None}) == 2)

    @given(choice=conventions, recorded_side=st.booleans())
    def test_the_only_choice_named_is_the_one_saved(
        self, *, choice: ConventionChoice | None, recorded_side: bool
    ) -> None:
        recorded, requested = (choice, None) if recorded_side else (None, choice)
        merge = create_choice_merge(recorded, requested)
        assert merge.merge_records().record.conventions == choice


class RescanMachine(RuleBasedStateMachine):
    """Edits code, scans it and sets findings aside, keeping every number ever given."""

    def __init__(self) -> None:
        super().__init__()
        self.code: list[FindingDraft] = []
        self.record = create_record([])
        self.given_numbers: dict[int, tuple[str, str, str, str]] = {}
        self.judged: dict[int, tuple[str, str]] = {}
        self.read_numbers: set[int] = set()
        self.only_moved = True

    @rule(drafts=st.lists(checker_drafts, min_size=1, max_size=4))
    def write_code(self, *, drafts: list[FindingDraft]) -> None:
        self.code.extend(drafts)
        self.only_moved = False

    @rule(data=st.data())
    def move_lines(self, *, data: st.DataObject) -> None:
        numbered = create_record(self.code).findings
        self.code = [create_draft(finding, line) for finding, line in move_copies(numbered, data)]

    @rule()
    def fix_the_highest_numbered_finding(self) -> None:
        if not self.record.findings:
            return

        highest = max(self.record.findings, key=lambda finding: finding.number)
        self.code = [item for item in self.code if identify(item) != identify(highest)]
        self.only_moved = False

    @rule(draft=reader_drafts)
    def record_a_reader_finding(self, *, draft: FindingDraft) -> None:
        self.record = self.record.add_draft(draft)
        self.given_numbers[self.record.last_number] = identify(draft)
        self.read_numbers.add(self.record.last_number)

    @rule(data=st.data(), reason=st.sampled_from(reasons))
    def set_aside(self, *, data: st.DataObject, reason: str) -> None:
        if not self.record.findings:
            return

        number = data.draw(st.sampled_from(sorted(self.record.numbers)))
        self.record = self.record.set_aside([number], reason)
        self.judged[number] = ('leave', reason)

    @rule()
    def scan(self) -> None:
        rescanned = msgspec.structs.replace(create_record(self.code), scope=scan_paths)
        merge = RescanMerge(previous=self.record, rescanned=rescanned, missing_paths=frozenset())
        scan = merge.merge_records()
        reused = set(scan.added).intersection(self.given_numbers)
        assert reused == set()
        if self.only_moved:
            assert map_places(scan.record.findings) == place_occurrences(
                self.record.findings, self.code
            )

        self.record = scan.record
        self.only_moved = True
        for finding in self.record.findings:
            self.given_numbers.setdefault(finding.number, identify(finding))

    @invariant()
    def numbers_name_what_they_were_given_to(self) -> None:
        renamed = {
            finding.number
            for finding in self.record.findings
            if self.given_numbers[finding.number] != identify(finding)
        }
        assert renamed == set()

    @invariant()
    def judgments_are_the_ones_given(self) -> None:
        changed = {
            finding.number
            for finding in self.record.findings
            if (finding.verdict, finding.reason) != self.judged.get(finding.number, ('open', ''))
        }
        assert changed == set()

    @invariant()
    def reader_findings_are_never_lost(self) -> None:
        assert self.read_numbers.difference(self.record.numbers) == set()


TestRescanMachine = RescanMachine.TestCase
