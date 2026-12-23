from collections import Counter
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING

import msgspec
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from hypothesis.stateful import invariant, rule
from worker_orchestration.services.findings.merging import RescanMerge, get_conventions_problem
from worker_orchestration.testing.copy_rescans import (
    agreeing_rescans,
    create_copies,
    create_copy_rescan,
    indistinct_rescans,
    overlapping_rescans,
)
from worker_orchestration.testing.findings import create_record
from worker_orchestration.testing.rescans import (
    RescanSteps,
    checker_sources,
    create_choice_merge,
    create_draft,
    describe,
    identify,
    judge_findings,
    judged_records,
    map_places,
    move_copies,
    place_occurrences,
    reader_sources,
    rescans,
    revised_rescans,
    scan_paths,
)

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingsRecord
    from worker_orchestration.schemas.plans import ConventionChoice


class TestRescanMerge:
    @given(previous=judged_records(), data=st.data())
    def test_moved_code_keeps_each_occurrence_judged_as_it_was(
        self, *, previous: FindingsRecord, data: st.DataObject
    ) -> None:
        moved = move_copies([item for item in previous.findings if not item.is_fixed], data)
        drafts = [create_draft(finding, line) for finding, line in moved]
        rescanned = msgspec.structs.replace(create_record(drafts), scope=scan_paths)
        merge = RescanMerge(previous=previous, rescanned=rescanned, missing_paths=frozenset())
        merged = merge.merge_records().record
        fixed = map_places(item for item in previous.findings if item.is_fixed)
        expected = {item.number: (line, item.verdict, item.reason) for item, line in moved}
        assert map_places(merged.findings) == fixed | expected

    @given(merge=rescans())
    def test_instruction_and_review_findings_survive(self, *, merge: RescanMerge) -> None:
        findings = merge.merge_records().record.findings
        lost = [
            finding
            for finding in merge.previous.findings
            if finding.source in reader_sources
            and finding.path not in merge.missing_paths
            and finding not in findings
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
            if finding.path in merge.missing_paths
        }
        assert gone.difference(dropped) == set()

    @given(merge=rescans())
    def test_the_record_holds_each_rescanned_and_retained_finding_once(
        self, *, merge: RescanMerge
    ) -> None:
        retained = [
            finding
            for finding in merge.previous.findings
            if finding.path not in merge.missing_paths
            and (
                finding.is_fixed
                or finding.source in reader_sources
                or finding.path not in merge.rescanned.scope
            )
        ]
        merged = merge.merge_records().record
        expected = Counter(map(describe, chain(retained, merge.rescanned.findings)))
        assert Counter(map(describe, merged.findings)) == expected

    @given(merge=rescans())
    def test_kept_added_and_dropped_partition_the_numbers(self, *, merge: RescanMerge) -> None:
        scan = merge.merge_records()
        merged_numbers = [finding.number for finding in scan.record.findings]
        assert Counter(chain(scan.kept, scan.added)) == Counter(merged_numbers)
        assert Counter(chain(scan.kept, scan.dropped)) == Counter(merge.previous.numbers)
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


class TestPairing:
    @given(merge=revised_rescans())
    def test_a_matched_finding_takes_all_but_its_judgment_from_the_rescan(
        self, *, merge: RescanMerge
    ) -> None:
        old = merge.previous.findings
        reported = {identify(item): describe(item) for item in merge.rescanned.findings}
        merged = merge.merge_records().record.findings
        judged = {item.number: (item.verdict, item.reason) for item in merged}
        assert judged == {item.number: (item.verdict, item.reason) for item in old}
        taken = {item.number: describe(item) for item in merged}
        assert taken == {item.number: reported[identify(item)] for item in old}

    @given(record=judged_records())
    def test_code_of_a_fixed_finding_found_again_is_a_new_open_finding(
        self, *, record: FindingsRecord
    ) -> None:
        previous = record.mark_fixed(record.numbers)
        checked = [item for item in previous.findings if item.source in checker_sources]
        found = create_record([create_draft(item, item.line) for item in checked])
        rescanned = msgspec.structs.replace(found, scope=scan_paths)
        merge = RescanMerge(previous=previous, rescanned=rescanned, missing_paths=frozenset())
        scan = merge.merge_records()
        history = [item for item in scan.record.findings if item.number in previous.numbers]
        new = [item for item in scan.record.findings if item.number in scan.added]
        assert {item.number: item for item in history} == {
            item.number: item for item in previous.findings
        }
        assert Counter(map(describe, new)) == Counter(map(describe, checked))
        assert {item.verdict for item in new}.issubset({'open'})


class TestCopies:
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
        old = sorted(merge.previous.findings, key=attrgetter('line'))
        new = sorted(merge.rescanned.findings, key=attrgetter('line'))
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
        problem = get_conventions_problem(recorded=recorded, requested=requested)
        refused = problem is not None
        assert refused == (len({recorded, requested} - {None}) == 2)

    @given(choice=conventions, recorded_side=st.booleans())
    def test_the_only_choice_named_is_the_one_saved(
        self, *, choice: ConventionChoice | None, recorded_side: bool
    ) -> None:
        recorded, requested = (choice, None) if recorded_side else (None, choice)
        merge = create_choice_merge(recorded, requested)
        assert merge.merge_records().record.conventions == choice


class RescanMachine(RescanSteps):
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
    def fixed_findings_stay_as_they_were(self) -> None:
        held = {item.number: item for item in self.record.findings if item.number in self.fixed}
        assert held == self.fixed

    @invariant()
    def reader_findings_are_never_lost(self) -> None:
        assert self.read_numbers.difference(self.record.numbers) == set()


TestRescanMachine = RescanMachine.TestCase
