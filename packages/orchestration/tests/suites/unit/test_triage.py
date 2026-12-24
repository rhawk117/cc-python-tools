from collections import Counter
from operator import attrgetter

from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.services.suites.triage import TriageOptions, UnreadFile, batch_files

OPTIONS = TriageOptions(max_files=3, max_lines=100)
unread_files = st.lists(
    st.builds(
        UnreadFile,
        path=st.from_regex(r'[a-z]{1,8}\.py', fullmatch=True),
        kind=st.sampled_from(('tests', 'source')),
        lines=st.integers(min_value=1, max_value=150),
    ),
    max_size=20,
    unique_by=attrgetter('path'),
)


class TestBatchFiles:
    @given(files=unread_files)
    def test_every_file_goes_to_exactly_one_reader(self, *, files: list[UnreadFile]) -> None:
        sent = Counter(path for batch in batch_files(files, OPTIONS) for path in batch.paths)
        assert sent == Counter(file.path for file in files)

    @given(files=unread_files)
    def test_a_reader_gets_files_of_one_kind(self, *, files: list[UnreadFile]) -> None:
        kinds = {file.path: file.kind for file in files}
        mixed = {
            path
            for batch in batch_files(files, OPTIONS)
            for path in batch.paths
            if kinds[path] != batch.kind
        }
        assert not mixed

    @given(files=unread_files)
    @example(files=[UnreadFile(path='a.py', kind='tests', lines=150)]).via('one oversized file')
    def test_only_a_single_file_may_pass_the_line_limit(self, *, files: list[UnreadFile]) -> None:
        lines = {file.path: file.lines for file in files}
        crowded = [
            batch
            for batch in batch_files(files, OPTIONS)
            if len(batch.paths) > 1 and sum(lines[path] for path in batch.paths) > OPTIONS.max_lines
        ]
        assert not crowded

    @given(files=unread_files)
    def test_readers_are_numbered_from_one(self, *, files: list[UnreadFile]) -> None:
        batches = batch_files(files, OPTIONS)
        numbers = {batch.number for batch in batches}
        assert numbers == set(range(1, len(batches) + 1))
