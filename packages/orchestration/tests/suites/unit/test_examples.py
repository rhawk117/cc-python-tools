import ast
import textwrap
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.schemas.suite_options import SuiteOptions
from worker_orchestration.services.suites.examples import (
    REGRESSION,
    CaseTableFinder,
    ExampleClusterFinder,
    SuiteModuleSurvey,
)

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingDraft

callee_names = st.from_regex(r'fn_[a-z_]{0,8}', fullmatch=True)


def survey_source(source: str) -> SuiteModuleSurvey:
    tree = ast.parse(textwrap.dedent(source))
    return SuiteModuleSurvey(relative_path='tests/unit/test_sample.py', tree=tree)


def write_examples(callee: str, count: int) -> str:
    return ''.join(
        f'def test_case_{index}():\n    assert {callee}({index}) == {index}\n\n'
        for index in range(count)
    )


class TestCaseTables:
    def find_table_subjects(self, source: str) -> set[tuple[str, ...]]:
        finder = CaseTableFinder(survey=survey_source(source))
        return {tuple(table.subjects) for table in finder.find_parametrize_tables()}

    def test_a_parametrized_test_is_a_table(self) -> None:
        subjects = self.find_table_subjects("""
            import pytest

            @pytest.mark.parametrize('value', [1, 2, 3])
            def test_value(value):
                assert value
        """)
        assert subjects == {('test_value',)}

    def test_a_fixture_with_params_is_a_table(self) -> None:
        subjects = self.find_table_subjects("""
            import pytest

            @pytest.fixture(params=['a', 'b'])
            def backend(request):
                return request.param
        """)
        assert subjects == {('backend',)}

    def test_a_given_test_is_not_a_table(self) -> None:
        subjects = self.find_table_subjects("""
            from hypothesis import given, strategies as st

            @given(st.integers())
            def test_value(value):
                assert value == value
        """)
        assert not subjects


class TestExampleClusters:
    def find_clusters(self, callee: str, count: int) -> list[FindingDraft]:
        survey = survey_source(write_examples(callee, count))
        return ExampleClusterFinder(survey=survey).find_example_clusters()

    @given(callee=callee_names, count=st.integers(SuiteOptions().example_cluster_size, 8))
    def test_enough_literal_examples_form_a_cluster(self, *, callee: str, count: int) -> None:
        clusters = self.find_clusters(callee, count)
        assert {cluster.matched for cluster in clusters} == {callee}

    @given(callee=callee_names, count=st.integers(0, SuiteOptions().example_cluster_size - 1))
    def test_too_few_examples_are_no_cluster(self, *, callee: str, count: int) -> None:
        assert not self.find_clusters(callee, count)

    @given(callee=callee_names, count=st.integers(SuiteOptions().example_cluster_size, 8))
    def test_a_cluster_names_every_test_in_it(self, *, callee: str, count: int) -> None:
        [cluster] = self.find_clusters(callee, count)
        assert set(cluster.subjects) == {f'test_case_{index}' for index in range(count)}


class TestMarks:
    @pytest.mark.regression
    def test_module_pytestmark_marks_every_test(self) -> None:
        survey = survey_source("""
            import pytest

            pytestmark = [pytest.mark.slow, pytest.mark.regression]

            def test_one():
                assert True
        """)
        assert survey.find_names_marked(REGRESSION) == {'test_one'}

    @pytest.mark.regression
    def test_a_class_decorator_marks_its_methods(self) -> None:
        survey = survey_source("""
            import pytest

            @pytest.mark.regression
            class TestCart:
                def test_add(self):
                    assert True
        """)
        assert survey.find_names_marked(REGRESSION) == {'TestCart::test_add'}

    @pytest.mark.regression
    def test_a_nested_class_carries_its_own_name_and_mark(self) -> None:
        survey = survey_source("""
            import pytest

            class TestOuter:
                class TestInner:
                    pytestmark = pytest.mark.regression

                    def test_nested(self):
                        assert True

                def test_plain(self):
                    assert True
        """)
        assert survey.find_names_marked(REGRESSION) == {'TestOuter::TestInner::test_nested'}
