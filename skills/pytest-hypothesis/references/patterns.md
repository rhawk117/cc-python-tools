# Patterns

Worked examples for the shapes SKILL.md names. The domain (`Upload`, `UploadService`, `MemoryUploadStorage`) is illustrative; every block ran green under pytest 9.2 and Hypothesis 6.174.

## Contents

- Scenario strategy that reuses an existing item
- Shared values across arguments
- Recursive structures
- Sampling
- Exact input-output tables
- Side-effect fixtures for process state
- Assertion helpers
- Stateful properties for orchestrators

## Scenario strategy that reuses an existing item

A mutable fake built inside the strategy is new for every example, so the property needs no fixture. The duplicate is drawn from what was stored; a freshly generated name would almost never collide.

```python
filenames = st.from_regex(r'[a-z]{1,12}\.(png|jpg)', fullmatch=True)
uploads = st.builds(Upload, filename=filenames, size=st.integers(1, 10_000))


@dataclass(slots=True, kw_only=True, frozen=True)
class DuplicateScenario:
    service: UploadService
    storage: MemoryUploadStorage
    duplicate: Upload


@st.composite
def duplicate_scenarios(draw: st.DrawFn) -> DuplicateScenario:
    stored = draw(
        st.lists(uploads, min_size=1, max_size=10, unique_by=attrgetter('filename'))
    )
    duplicate = draw(st.sampled_from(stored))
    storage = MemoryUploadStorage(uploads={upload.filename: upload for upload in stored})
    return DuplicateScenario(
        service=UploadService(storage=storage), storage=storage, duplicate=duplicate
    )


class TestStoreUploadProperty:
    @given(scenario=duplicate_scenarios())
    def test_duplicate_is_rejected(self, scenario: DuplicateScenario) -> None:
        stored_before = len(scenario.storage)
        with pytest.raises(VaultError):
            scenario.service.store(scenario.duplicate)
        assert len(scenario.storage) == stored_before
```

## Shared values across arguments

Every strategy built from the same `st.shared` key gets the same draw within one example.

```python
def oversized_uploads_for(limit: int) -> SearchStrategy[Upload]:
    return st.builds(Upload, filename=filenames, size=st.integers(min_value=limit + 1))


class TestUploadLimit:
    limits = st.shared(st.integers(min_value=1, max_value=10_000), key='max-bytes')
    limited_options = st.builds(UploadOptions, max_bytes=limits)
    oversized_uploads = limits.flatmap(oversized_uploads_for)

    @given(options=limited_options, upload=oversized_uploads)
    def test_upload_over_the_limit_is_too_large(
        self, options: UploadOptions, upload: Upload
    ) -> None:
        issue = UploadPolicy(upload=upload, options=options).get_storage_issues()
        assert isinstance(issue, UploadTooLargeError)
```

## Recursive structures

The test builds the real structure from the drawn value and derives the expected answer from the same value. This one writes files, so it belongs in an integration tier.

```python
type FolderTree = dict[str, FolderTree | bytes]

entry_names = st.from_regex(r'[a-z]{1,8}', fullmatch=True)
file_contents = st.binary(max_size=64)


def nest_folders(children: SearchStrategy[FolderTree]) -> SearchStrategy[FolderTree]:
    return st.dictionaries(entry_names, children | file_contents, max_size=4)


folder_trees = st.recursive(
    st.dictionaries(entry_names, file_contents, max_size=4), nest_folders, max_leaves=20
)


def write_tree(root: Path, tree: FolderTree) -> set[Path]:
    written: set[Path] = set()
    for name, entry in tree.items():
        path = root.joinpath(name)
        if isinstance(entry, bytes):
            path.write_bytes(entry)
            written.add(path)
            continue
        path.mkdir()
        written |= write_tree(path, entry)
    return written


class TestListFiles:
    @given(tree=folder_trees)
    def test_lists_every_written_file(
        self, tmp_path_factory: pytest.TempPathFactory, tree: FolderTree
    ) -> None:
        root = tmp_path_factory.mktemp('tree')
        written = {path.relative_to(root) for path in write_tree(root, tree)}
        assert list_files(root) == written
```

## Sampling

```python
class TestUploadKinds:
    kind_subsets = st.frozensets(st.sampled_from(UploadKind), min_size=1)
    kind_queues = st.lists(st.sampled_from(UploadKind), min_size=1, unique=True)

    @given(kinds=kind_subsets)
    def test_filter_keeps_only_requested_kinds(self, kinds: frozenset[UploadKind]) -> None:
        unexpected = {kind for kind in select_kinds(kinds) if kind not in kinds}
        assert not unexpected

    @given(queue=kind_queues, data=st.data())
    def test_cancelled_kind_leaves_the_queue(
        self, queue: list[UploadKind], data: st.DataObject
    ) -> None:
        cancelled = data.draw(st.sampled_from(queue), label='cancelled')
        assert cancelled not in cancel_kind(queue, cancelled)
```

## Exact input-output tables

Hypothesis runs each case once and stops when the table is exhausted ("nothing left to do" in `--hypothesis-show-statistics`). A failure prints the case, so give it a `name`.

```python
@dataclass(slots=True, kw_only=True, frozen=True)
class SizeLabelCase:
    name: str
    size: int
    expected: str


class TestSizeLabel:
    cases = st.sampled_from((
        SizeLabelCase(name='bytes', size=512, expected='512 B'),
        SizeLabelCase(name='one kibibyte', size=1_024, expected='1 KiB'),
    ))

    @given(case=cases)
    def test_matches_the_table(self, case: SizeLabelCase) -> None:
        assert size_label(case.size) == case.expected
```

## Side-effect fixtures for process state

The patch is a context manager in the testkit. A fixture named for the state it creates enters it, and the tests that depend on that state apply the fixture with `usefixtures`. A property enters the context manager per example instead.

```python
@contextmanager
def isolated_home(home: Path) -> Generator[None]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('HOME', str(home))
        yield
```

```python
@pytest.fixture
def home_in_scratch(tmp_path: Path) -> Generator[None]:
    with isolated_home(tmp_path):
        yield


@pytest.mark.usefixtures('home_in_scratch')
class TestHomeDiscovery:
    def test_home_is_the_scratch_folder(self, tmp_path: Path) -> None:
        assert Path.home() == tmp_path


class TestHomeProperty:
    @given(folder=st.from_regex(r'[a-z]{1,8}', fullmatch=True))
    def test_home_follows_the_folder(
        self, tmp_path_factory: pytest.TempPathFactory, folder: str
    ) -> None:
        home = tmp_path_factory.mktemp(folder)
        with isolated_home(home):
            assert Path.home() == home
```

## Assertion helpers

An assertion several tests make becomes `assert_<claim>`: it takes values, asserts and returns nothing. Without `pytest.register_assert_rewrite('<testkit>')` in the root `conftest.py`, a failing testkit helper reports a bare `AssertionError` with no values; with it, the report shows `assert not ['a.txt']`.

```python
def assert_same_files(expected: Path, actual: Path, names: Iterable[str]) -> None:
    __tracebackhide__ = True
    _, mismatched, unreadable = filecmp.cmpfiles(expected, actual, names, shallow=False)
    assert not mismatched
    assert not unreadable
```

A testkit outside `tests/` needs ruff's `S101` (assert) rule ignored for its path.

## Stateful properties for orchestrators

Bundles are lifecycle states; `consumes` moves an item between them. The invariant compares the object with a plain model after every step. A step that takes from the model takes the expected value before asserting.

```python
def has_pending(machine: DispatcherMachine) -> bool:
    return bool(machine.model_pending)


class DispatcherMachine(RuleBasedStateMachine):
    submitted = Bundle('submitted')
    claimed = Bundle('claimed')
    completed = Bundle('completed')

    @initialize()
    def start(self) -> None:
        self.dispatcher = JobDispatcher()
        self.job_numbers = count()
        self.model_pending: deque[JobId] = deque()
        self.model_claimed: set[JobId] = set()

    @rule(target=submitted)
    def submit(self) -> JobId:
        job_id = f'job-{next(self.job_numbers)}'
        self.dispatcher.submit(job_id)
        self.model_pending.append(job_id)
        return job_id

    @precondition(has_pending)
    @rule(target=claimed)
    def claim(self) -> JobId:
        expected = self.model_pending.popleft()
        job_id = self.dispatcher.claim()
        assert job_id == expected
        self.model_claimed.add(expected)
        return expected

    @rule(target=completed, job_id=consumes(claimed))
    def complete(self, job_id: JobId) -> JobId:
        self.dispatcher.complete(job_id)
        self.model_claimed.remove(job_id)
        return job_id

    @rule(job_id=completed)
    def complete_twice_is_rejected(self, job_id: JobId) -> None:
        with pytest.raises(JobNotClaimedError):
            self.dispatcher.complete(job_id)

    @invariant()
    def matches_model(self) -> None:
        assert set(self.dispatcher.pending) == set(self.model_pending)
        assert self.dispatcher.claimed == self.model_claimed


TestDispatcher = DispatcherMachine.TestCase
```

Changing the dispatcher's queue from FIFO to LIFO shrinks to: two `submit` steps, one `claim`, `AssertionError: 'job-1' == 'job-0'`.
