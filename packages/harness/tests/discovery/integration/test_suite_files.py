from pathlib import Path, PurePosixPath

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_harness.core.exception import MissingTargetError, OutsideRootError
from test_harness.schemas.config import SuitePaths
from test_harness.services.discovery import SuiteFiles


class TestSuiteWalk:
    paths = SuitePaths(prune=('.*/', 'node_modules'))
    pruned_folders = frozenset({'.venv', 'node_modules', 'generated'})
    folders = st.sampled_from((
        'tests',
        'tests/unit',
        'src/app',
        '.venv/lib',
        'node_modules/x',
        'tests/generated',
        '',
    ))
    file_names = st.sampled_from((
        'test_alpha.py',
        'conftest.py',
        'helpers.py',
        'notes.txt',
    ))
    layouts = st.sets(st.tuples(folders, file_names), max_size=12)

    def create_layout(self, root: Path, layout: set[tuple[str, str]]) -> set[PurePosixPath]:
        created = {PurePosixPath(folder, name) for folder, name in layout}
        root.joinpath('.gitignore').write_text('generated/\n', encoding='utf-8')
        for relative in created:
            target = root.joinpath(relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('', encoding='utf-8')
        return created

    def is_expected(self, relative: PurePosixPath) -> bool:
        pruned = not self.pruned_folders.isdisjoint(relative.parts)
        return relative.suffix == '.py' and self.paths.matches(relative) and not pruned

    @given(layout=layouts)
    def test_walk_finds_included_files_outside_pruned_and_ignored_folders(
        self, tmp_path_factory: pytest.TempPathFactory, *, layout: set[tuple[str, str]]
    ) -> None:
        root = tmp_path_factory.mktemp('suite')
        created = self.create_layout(root, layout)
        found = {
            PurePosixPath(path.relative_to(root).as_posix())
            for path in SuiteFiles(root=root, paths=self.paths).iter_files()
        }
        assert found == set(filter(self.is_expected, created))


class TestResolveTargets:
    @pytest.fixture
    def suite_with_loose_script(self, tmp_path: Path) -> SuiteFiles:
        tmp_path.joinpath('scripts').mkdir()
        tmp_path.joinpath('scripts', 'tool.py').write_text('', encoding='utf-8')
        return SuiteFiles(root=tmp_path.resolve(), paths=SuitePaths())

    def test_explicit_file_is_kept_even_outside_the_patterns(
        self, suite_with_loose_script: SuiteFiles
    ) -> None:
        loose = suite_with_loose_script.root.joinpath('scripts', 'tool.py')
        resolved = suite_with_loose_script.resolve_targets([Path('scripts/tool.py')])
        assert isinstance(resolved, list)
        assert set(resolved) == {loose}

    def test_missing_target_is_reported(self, suite_with_loose_script: SuiteFiles) -> None:
        resolved = suite_with_loose_script.resolve_targets([Path('no/such/dir')])
        assert isinstance(resolved, MissingTargetError)

    def test_target_outside_the_root_is_reported(self, suite_with_loose_script: SuiteFiles) -> None:
        outside = suite_with_loose_script.root.parent
        resolved = suite_with_loose_script.resolve_targets([outside])
        assert isinstance(resolved, OutsideRootError)
