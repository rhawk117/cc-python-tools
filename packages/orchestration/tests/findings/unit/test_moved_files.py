from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.services.findings.moved_files import RecordedPath, trace_path


class TestTracePath:
    paths = st.sampled_from(('src/a.py', 'src/b.py', 'src/c.py'))
    targets = st.sampled_from(('moved/a.py', 'moved/b.py'))
    mappings = st.dictionaries(paths, targets)
    earlier_sources = st.one_of(st.none(), st.sampled_from(('old/a.py', 'old/b.py')))
    recorded_paths = st.builds(RecordedPath, path=paths, is_present=st.booleans())
    present_paths = st.builds(RecordedPath, path=paths, is_present=st.just(value=True))
    missing_paths = st.builds(RecordedPath, path=paths, is_present=st.just(value=False))

    def trace(self, recorded: RecordedPath, earlier: str | None, renames: dict[str, str]) -> str:
        sources = {recorded.path: earlier} if earlier else {}
        return trace_path(recorded, sources, renames)

    @given(recorded=recorded_paths, earlier=earlier_sources, renames=mappings, target=targets)
    def test_a_reported_rename_of_the_source_wins(
        self,
        *,
        recorded: RecordedPath,
        earlier: str | None,
        renames: dict[str, str],
        target: str,
    ) -> None:
        source = earlier or recorded.path
        assert self.trace(recorded, earlier, renames | {source: target}) == target

    @given(recorded=present_paths, earlier=earlier_sources, renames=mappings)
    def test_without_a_rename_a_present_file_stays(
        self, *, recorded: RecordedPath, earlier: str | None, renames: dict[str, str]
    ) -> None:
        unrelated = {old: new for old, new in renames.items() if old != (earlier or recorded.path)}
        assert self.trace(recorded, earlier, unrelated) == recorded.path

    @given(recorded=missing_paths, earlier=earlier_sources, renames=mappings)
    def test_without_a_rename_a_missing_file_goes_back_to_its_source(
        self, *, recorded: RecordedPath, earlier: str | None, renames: dict[str, str]
    ) -> None:
        source = earlier or recorded.path
        unrelated = {old: new for old, new in renames.items() if old != source}
        assert self.trace(recorded, earlier, unrelated) == source
