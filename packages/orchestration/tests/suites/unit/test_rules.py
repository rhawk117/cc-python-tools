from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.core.exception import (
    MisplacedCandidateError,
    SubjectCountError,
    UnknownRuleError,
)
from worker_orchestration.schemas.candidate_rules import CandidateRule
from worker_orchestration.services.suites.rules import CandidatePolicy

TEST_PATH = 'tests/unit/test_a.py'
SOURCE_PATH = 'src/pkg/a.py'
rules = st.sampled_from(tuple(CandidateRule))
subject_names = st.from_regex(r'[a-z_]{1,8}', fullmatch=True)


def create_policy(rule: str, subjects: list[str], *, on_tests: bool) -> CandidatePolicy:
    path = TEST_PATH if on_tests else SOURCE_PATH
    return CandidatePolicy(
        rule=rule,
        path=path,
        subjects=subjects,
        test_paths=frozenset({TEST_PATH}),
    )


class TestCandidatePolicy:
    @given(rule=rules, subjects=st.lists(subject_names, max_size=5))
    def test_a_count_outside_the_shape_is_refused(
        self, *, rule: CandidateRule, subjects: list[str]
    ) -> None:
        policy = create_policy(rule, subjects, on_tests=rule.shape.on_tests)
        refused = isinstance(policy.get_candidate_problem(), SubjectCountError)
        assert refused != rule.shape.accepts_count(len(subjects))

    @given(rule=rules, data=st.data())
    def test_a_candidate_on_the_wrong_kind_of_file_is_refused(
        self, *, rule: CandidateRule, data: st.DataObject
    ) -> None:
        count = rule.shape.min_subjects
        subjects = data.draw(st.lists(subject_names, min_size=count, max_size=count))
        policy = create_policy(rule, subjects, on_tests=not rule.shape.on_tests)
        assert isinstance(policy.get_candidate_problem(), MisplacedCandidateError)

    @given(rule=rules, data=st.data())
    def test_a_well_formed_candidate_passes(
        self, *, rule: CandidateRule, data: st.DataObject
    ) -> None:
        count = rule.shape.min_subjects
        subjects = data.draw(st.lists(subject_names, min_size=count, max_size=count))
        policy = create_policy(rule, subjects, on_tests=rule.shape.on_tests)
        assert policy.get_candidate_problem() is None

    def test_an_unknown_rule_is_refused(self) -> None:
        policy = create_policy('invariant', ['total'], on_tests=False)
        assert isinstance(policy.get_candidate_problem(), UnknownRuleError)
