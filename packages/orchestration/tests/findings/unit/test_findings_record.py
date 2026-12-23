from typing import TYPE_CHECKING

import msgspec
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.testing.findings import (
    create_record,
    finding_drafts,
    findings_records,
)
from worker_orchestration.testing.rescans import judged_records, scan_paths

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingDraft

commit_ids = st.from_regex(r'[0-9a-f]{40}', fullmatch=True)
recordable_paths = (*scan_paths, 'AGENTS.md', 'CLAUDE.md')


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


def create_renames(paths: set[str]) -> dict[str, str]:
    return {path: f'moved/{path}' for path in paths}


class TestFollowRenames:
    renames = st.sets(st.sampled_from(recordable_paths)).map(create_renames)
    commits = st.one_of(st.none(), commit_ids)
    uncommitted = st.dictionaries(st.sampled_from(recordable_paths), st.just('moved/x.py'))

    @given(record=judged_records(), renames=renames, commit=commits, uncommitted=uncommitted)
    def test_only_the_paths_and_the_commit_fields_change(
        self,
        *,
        record: FindingsRecord,
        renames: dict[str, str],
        commit: str | None,
        uncommitted: dict[str, str],
    ) -> None:
        new_names = {path: renames.get(path, path) for path in recordable_paths}
        expected = msgspec.structs.replace(
            record,
            findings=tuple(
                msgspec.structs.replace(item, path=new_names[item.path]) for item in record.findings
            ),
            scope=tuple(new_names[path] for path in record.scope),
            test_paths=frozenset(new_names[path] for path in record.test_paths),
            instruction_files={
                new_names[path]: tuple(new_names[item] for item in governed)
                for path, governed in record.instruction_files.items()
            },
            commit=commit,
            uncommitted_renames=uncommitted,
        )
        assert record.follow_renames(renames, commit, uncommitted) == expected


class TestRecordFields:
    @given(record=judged_records(), commit=st.one_of(st.none(), commit_ids))
    def test_a_record_with_nothing_uncommitted_writes_no_renames_and_loads(
        self, *, record: FindingsRecord, commit: str | None
    ) -> None:
        saved = msgspec.json.encode(msgspec.structs.replace(record, commit=commit))
        loaded = msgspec.json.decode(saved, type=FindingsRecord)
        assert 'uncommitted_renames' not in msgspec.json.decode(saved)
        assert loaded.commit == commit
        assert loaded.uncommitted_renames == {}

    @given(record=judged_records())
    def test_a_record_saved_without_the_new_fields_still_loads(
        self, *, record: FindingsRecord
    ) -> None:
        saved = msgspec.json.encode(record)
        loaded = msgspec.json.decode(saved, type=FindingsRecord)
        assert not {'commit', 'uncommitted_renames'} & msgspec.json.decode(saved).keys()
        assert loaded.commit is None
        assert {item.number: item.path for item in loaded.findings} == {
            item.number: item.path for item in record.findings
        }
