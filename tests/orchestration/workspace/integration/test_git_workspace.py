from typing import TYPE_CHECKING

from worker_orchestration.workspace.snapshot import DELETED, TreeSnapshot

if TYPE_CHECKING:
    from worker_orchestration.workspace.repository import GitWorkspace

    from tests.harness.support.repositories import SampleRepository


class TestSnapshots:
    def test_a_clean_tree_has_an_empty_snapshot(self, workspace: GitWorkspace) -> None:
        assert workspace.take_snapshot() == TreeSnapshot()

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
        assert baseline.find_changed_paths(workspace.take_snapshot()) == {'src/demo/urls.py'}

    def test_the_state_folder_stays_out_of_snapshots(self, workspace: GitWorkspace) -> None:
        workspace.state_folder.write_document(TreeSnapshot(), 'baseline.json')
        assert workspace.take_snapshot() == TreeSnapshot()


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
