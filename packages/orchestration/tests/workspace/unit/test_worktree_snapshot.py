from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.schemas.snapshot import DELETED, WorktreeSnapshot

snapshots = st.builds(
    WorktreeSnapshot,
    commit=st.sampled_from(('5e6f', None)),
    files=st.dictionaries(
        st.sampled_from(('a.py', 'b.py', 'c.py', 'd.py')),
        st.sampled_from(('1a2b', '3c4d', DELETED)),
    ),
)


class TestWorktreeSnapshot:
    @given(snapshot=snapshots)
    def test_a_snapshot_has_no_changes_against_itself(self, *, snapshot: WorktreeSnapshot) -> None:
        assert not snapshot.find_changed_paths(snapshot)

    @given(earlier=snapshots, later=snapshots)
    def test_changes_read_the_same_in_both_directions(
        self, *, earlier: WorktreeSnapshot, later: WorktreeSnapshot
    ) -> None:
        forward = earlier.find_changed_paths(later)
        assert forward == later.find_changed_paths(earlier)

    @given(earlier=snapshots, later=snapshots)
    def test_unchanged_paths_hold_the_same_content(
        self, *, earlier: WorktreeSnapshot, later: WorktreeSnapshot
    ) -> None:
        changed = earlier.find_changed_paths(later)
        every_path = earlier.files.keys() | later.files.keys()
        drifted = {
            path
            for path in every_path.difference(changed)
            if earlier.files.get(path) != later.files.get(path)
        }
        assert not drifted
