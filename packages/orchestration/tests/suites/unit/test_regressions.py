from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.adapters.history import FixedFile
from worker_orchestration.services.suites.examples import SuiteModuleSurvey
from worker_orchestration.services.suites.regressions import RegressionSearch, map_digests

TEST_PATH = 'tests/test_a.py'
plain_names = st.from_regex(r'test_[a-f]{1,6}', fullmatch=True)
bug_markers = st.sampled_from(('issue', 'bug', 'gh', 'regression'))


def survey_source(source: str, path: str = TEST_PATH) -> SuiteModuleSurvey:
    survey = SuiteModuleSurvey.parse(source, path)
    assert survey is not None
    return survey


def write_test(name: str, docstring: str = '') -> str:
    return f'def {name}():\n    """{docstring}"""\n    assert run() == 1\n'


def lock_names(source: str, *fixed_files: FixedFile, path: str = TEST_PATH) -> set[str]:
    search = RegressionSearch(surveys=[survey_source(source, path)], fixed_files=fixed_files)
    return {test.name for test in search.lock_tests()}


class TestRegressionSearch:
    @given(name=plain_names)
    def test_an_ordinary_test_is_not_locked(self, *, name: str) -> None:
        assert not lock_names(write_test(name))

    @given(name=plain_names, marker=bug_markers, number=st.integers(min_value=1))
    def test_a_test_named_after_a_bug_is_locked(
        self, *, name: str, marker: str, number: int
    ) -> None:
        bug_test = f'{name}_{marker}_{number}'
        assert lock_names(write_test(bug_test)) == {bug_test}

    @given(name=plain_names, number=st.integers(min_value=1))
    def test_a_docstring_that_names_an_issue_locks_the_test(
        self, *, name: str, number: int
    ) -> None:
        assert lock_names(write_test(name, f'Pins #{number}.')) == {name}

    def test_a_mark_on_the_module_locks_every_test_in_it(self) -> None:
        source = (
            'import pytest\n\npytestmark = pytest.mark.regression\n\n'
            f'{write_test("test_a")}\n{write_test("test_b")}'
        )
        assert lock_names(source) == {'test_a', 'test_b'}

    @given(
        old=plain_names, new=plain_names, current_path=st.sampled_from((TEST_PATH, 'tests/b.py'))
    )
    @example(old='test_a', new='test_b', current_path='tests/b.py').via('the file moved later')
    def test_only_the_test_a_fix_added_is_locked(
        self, *, old: str, new: str, current_path: str
    ) -> None:
        before, after = write_test(old), f'{write_test(old)}\n{write_test(new)}'
        fixed = FixedFile(path=TEST_PATH, subject='fix: it', before=before, after=after)
        assert lock_names(after, fixed, path=current_path) == {new} - {old}


class TestDigests:
    @given(name=plain_names, blank_lines=st.integers(min_value=0, max_value=3))
    def test_formatting_leaves_the_digest_alone(self, *, name: str, blank_lines: int) -> None:
        source = write_test(name)
        spaced = '\n' * blank_lines + source.replace(' == ', '  ==  ')
        assert map_digests([survey_source(source)]) == map_digests([survey_source(spaced)])

    @given(name=plain_names, value=st.integers(min_value=2, max_value=99))
    def test_another_expected_value_changes_the_digest(self, *, name: str, value: int) -> None:
        source = write_test(name)
        edited = source.replace('== 1', f'== {value}')
        assert map_digests([survey_source(source)]) != map_digests([survey_source(edited)])
