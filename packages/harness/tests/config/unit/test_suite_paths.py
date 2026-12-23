from pathlib import PurePosixPath, PureWindowsPath

from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.schemas.config import SuitePaths


class TestSuitePaths:
    paths = SuitePaths()
    folders = st.lists(st.from_regex(r'[a-z][a-z0-9_]{0,8}', fullmatch=True), max_size=4)
    stems = st.from_regex(r'[a-z0-9_]{1,8}', fullmatch=True)
    module_names = st.from_regex(r'[a-z][a-z0-9_]{0,8}\.(py|txt|toml)', fullmatch=True)

    @given(folders=folders, name=module_names)
    @example(folders=[], name='conftest.py').via('root conftest')
    @example(folders=['tests'], name='helpers.py').via('helper inside tests')
    def test_posix_and_windows_paths_match_alike(self, *, folders: list[str], name: str) -> None:
        posix = PurePosixPath(*folders, name)
        windows = PureWindowsPath(*folders, name)
        assert self.paths.matches(posix) == self.paths.matches(windows)

    @given(folders=folders, stem=stems)
    def test_test_modules_match_at_any_depth(self, *, folders: list[str], stem: str) -> None:
        assert self.paths.matches(PurePosixPath(*folders, f'test_{stem}.py'))

    @given(folders=folders, stem=stems)
    def test_non_python_files_under_tests_do_not_match(
        self, *, folders: list[str], stem: str
    ) -> None:
        assert not self.paths.matches(PurePosixPath('tests', *folders, f'{stem}.txt'))
