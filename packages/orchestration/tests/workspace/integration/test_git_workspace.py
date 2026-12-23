from dataclasses import dataclass, field
from itertools import chain
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import pygit2
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.adapters.repository import GitWorkspace
from worker_orchestration.core.exception import MissingBaselineCommitError
from worker_orchestration.schemas.snapshot import DELETED, WorktreeSnapshot

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path


class TestSnapshots:
    def test_a_clean_tree_has_an_empty_snapshot(self, workspace: GitWorkspace) -> None:
        assert not workspace.take_snapshot().files

    def test_edits_new_files_and_deletions_are_captured(
        self, sample: SampleRepository, workspace: GitWorkspace
    ) -> None:
        sample.write_files({'src/demo/urls.py': 'EDITED = True\n', 'notes.txt': 'new\n'})
        sample.root.joinpath('src/demo/AGENTS.md').unlink()
        snapshot = workspace.take_snapshot()
        assert set(snapshot.files) == {
            'src/demo/urls.py',
            'notes.txt',
            'src/demo/AGENTS.md',
        }

    def test_a_deleted_file_is_marked_deleted(
        self, sample: SampleRepository, workspace: GitWorkspace
    ) -> None:
        sample.root.joinpath('src/demo/AGENTS.md').unlink()
        assert workspace.take_snapshot().files['src/demo/AGENTS.md'] == DELETED

    def test_editing_an_already_dirty_file_counts_as_a_change(
        self, sample: SampleRepository, workspace: GitWorkspace
    ) -> None:
        sample.write_files({'src/demo/urls.py': 'FIRST = True\n'})
        baseline = workspace.take_snapshot()
        sample.write_files({'src/demo/urls.py': 'SECOND = True\n'})
        assert workspace.find_changes_since(baseline) == {'src/demo/urls.py'}

    def test_the_state_folder_stays_out_of_snapshots(self, workspace: GitWorkspace) -> None:
        workspace.state_folder.write_document(WorktreeSnapshot(commit=None), 'baseline.json')
        assert not workspace.take_snapshot().files


class TestDiscovery:
    def test_any_folder_inside_finds_the_root(
        self, sample: SampleRepository, workspace: GitWorkspace
    ) -> None:
        assert workspace.root == sample.root.resolve()

    def test_the_changed_files_since_a_revision_are_listed(
        self, sample: SampleRepository, workspace: GitWorkspace
    ) -> None:
        sample.write_files({'src/demo/extra.py': 'EXTRA = 1\n'})
        changed = workspace.list_changed_python_files('HEAD')
        assert not isinstance(changed, Exception)
        assert {path.name for path in changed} == {'extra.py'}


@dataclass(slots=True, kw_only=True, frozen=True)
class Checkout:
    sample: SampleRepository
    files: dict[str, str] = field(default_factory=dict)
    committed: dict[str, str] = field(default_factory=dict)


@runtime_checkable
class Step(Protocol):
    def apply(self, checkout: Checkout) -> None: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class Write:
    path: str
    content: str

    def apply(self, checkout: Checkout) -> None:
        checkout.sample.write_files({self.path: self.content})
        checkout.files[self.path] = self.content


@dataclass(slots=True, kw_only=True, frozen=True)
class Delete:
    path: str

    def apply(self, checkout: Checkout) -> None:
        checkout.sample.root.joinpath(self.path).unlink(missing_ok=True)
        checkout.files.pop(self.path, None)


@dataclass(slots=True, kw_only=True, frozen=True)
class Commit:
    def apply(self, checkout: Checkout) -> None:
        index = checkout.sample.repository.index
        root = checkout.sample.root
        gone = [entry.path for entry in index if not root.joinpath(entry.path).exists()]
        for path in gone:
            index.remove(path)
        checkout.sample.commit_files('change', {})
        checkout.committed.clear()
        checkout.committed.update(checkout.files)


STATE_PATH = '.python-agent-tools/plan.yaml'
PATHS = ('a.py', 'src/b.py', STATE_PATH, '.python-agent-tools.md')

paths = st.sampled_from(PATHS)
contents = st.sampled_from(('one\n', 'two\n', ''))
committed_files = st.dictionaries(paths, contents)
step_lists = st.lists(
    st.one_of(
        st.builds(Write, path=paths, content=contents),
        st.builds(Delete, path=paths),
        st.just(Commit()),
    ),
    max_size=6,
)


def apply_steps(checkout: Checkout, steps: Iterable[Step]) -> None:
    for step in steps:
        step.apply(checkout)


def create_checkout(tmp_path_factory: pytest.TempPathFactory) -> Checkout:
    return Checkout(sample=SampleRepository.create(tmp_path_factory.mktemp('repo')))


def create_writes(files: dict[str, str]) -> Iterator[Step]:
    return (Write(path=path, content=content) for path, content in files.items())


def discover_workspace(sample: SampleRepository) -> GitWorkspace:
    workspace = GitWorkspace.discover(sample.root)
    assert isinstance(workspace, GitWorkspace)
    return workspace


class TestChangesSinceABaseline:
    @given(committed=committed_files, before=step_lists, after=step_lists)
    @example(
        committed={'a.py': 'one\n'},
        before=[],
        after=[Write(path='a.py', content='two\n'), Commit()],
    ).via('an edit that was committed')
    @example(
        committed={'a.py': 'one\n'},
        before=[Write(path='a.py', content='two\n')],
        after=[Commit()],
    ).via('dirty at the baseline, committed unchanged')
    @example(
        committed={'a.py': 'one\n'},
        before=[],
        after=[
            Write(path='a.py', content='two\n'),
            Commit(),
            Write(path='a.py', content='one\n'),
        ],
    ).via('edited, committed and restored')
    @example(
        committed={'a.py': 'one\n'},
        before=[Write(path='a.py', content='two\n')],
        after=[Write(path='a.py', content='one\n')],
    ).via('dirty at the baseline, then back to HEAD')
    @example(
        committed={'a.py': 'one\n'},
        before=[],
        after=[Write(path='src/b.py', content='one\n'), Delete(path='a.py')],
    ).via('new and deleted, not committed')
    @example(
        committed={'a.py': 'one\n'},
        before=[],
        after=[Write(path='src/b.py', content='one\n'), Delete(path='a.py'), Commit()],
    ).via('new and deleted, committed')
    @example(
        committed={STATE_PATH: 'one\n'},
        before=[],
        after=[Write(path=STATE_PATH, content='two\n'), Commit()],
    ).via('a committed state file')
    @example(
        committed={},
        before=[Write(path='a.py', content='one\n')],
        after=[Write(path='src/b.py', content='one\n')],
    ).via('a repository without a commit')
    @example(
        committed={},
        before=[Write(path='a.py', content='one\n')],
        after=[Commit()],
    ).via('the first commit comes after the baseline')
    def test_changes_are_the_paths_whose_content_differs_from_the_baseline(
        self,
        tmp_path_factory: pytest.TempPathFactory,
        *,
        committed: dict[str, str],
        before: list[Step],
        after: list[Step],
    ) -> None:
        checkout = create_checkout(tmp_path_factory)
        first_commit = [Commit()] if committed else []
        apply_steps(checkout, chain(create_writes(committed), first_commit, before))
        workspace = discover_workspace(checkout.sample)
        baseline = workspace.take_snapshot()
        at_baseline = dict(checkout.files)

        apply_steps(checkout, after)

        differing = {path for path in PATHS if at_baseline.get(path) != checkout.files.get(path)}
        assert workspace.find_changes_since(baseline) == differing - {STATE_PATH}


class TestChangedPythonFiles:
    @pytest.mark.regression
    @given(committed=committed_files, after=step_lists)
    @example(
        committed={},
        after=[Write(path='src/b.py', content='one\n'), Commit()],
    ).via('regression: a committed new file was left out')
    @example(
        committed={'a.py': 'one\n'},
        after=[Write(path='a.py', content='two\n'), Commit(), Delete(path='a.py')],
    ).via('changed, then deleted and not committed')
    @example(
        committed={'a.py': 'one\n'},
        after=[Delete(path='a.py'), Commit()],
    ).via('a committed deletion')
    def test_lists_the_existing_python_files_changed_since_the_base(
        self,
        tmp_path_factory: pytest.TempPathFactory,
        *,
        committed: dict[str, str],
        after: list[Step],
    ) -> None:
        checkout = create_checkout(tmp_path_factory)
        apply_steps(checkout, chain(create_writes(committed), [Commit()]))
        workspace = discover_workspace(checkout.sample)
        base = str(checkout.sample.repository.head.target)
        at_base = dict(checkout.files)

        apply_steps(checkout, after)

        head = checkout.committed
        expected = {
            workspace.root.joinpath(path)
            for path, content in checkout.files.items()
            if path.endswith('.py') and not at_base.get(path) == head.get(path) == content
        }
        listed = workspace.list_changed_python_files(base)
        assert isinstance(listed, list)
        assert set(listed) == expected


class TestMissingBaselineCommit:
    blob_id = str(pygit2.hash(b'one\n'))
    ids_of_no_commit = st.one_of(
        st.text(alphabet='0123456789abcdef', min_size=40, max_size=40),
        st.just(blob_id),
    )

    @given(commit=ids_of_no_commit)
    @example(commit='0' * 40).via('an object the repository does not hold')
    @example(commit=blob_id).via('an object that is not a commit')
    def test_a_baseline_commit_that_is_not_there_is_an_error(
        self, tmp_path_factory: pytest.TempPathFactory, *, commit: str
    ) -> None:
        sample = SampleRepository.create(tmp_path_factory.mktemp('repo'))
        sample.commit_files('initial', {'a.py': 'one\n'})

        found = discover_workspace(sample).find_changes_since(WorktreeSnapshot(commit=commit))

        assert isinstance(found, MissingBaselineCommitError)


class TestHeadCommit:
    def test_head_commit_is_none_before_the_first_commit(self, tmp_path: Path) -> None:
        sample = SampleRepository.create(tmp_path.joinpath('repo'))
        workspace = discover_workspace(sample)
        unborn = workspace.head_commit
        commit = sample.commit_files('initial', {'a.py': 'one\n'})
        assert unborn is None
        assert workspace.head_commit == commit
