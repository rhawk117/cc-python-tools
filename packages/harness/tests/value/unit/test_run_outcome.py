from pathlib import Path
from xml.etree import ElementTree as ET

from hypothesis import given
from hypothesis import strategies as st
from test_harness.adapters.runner import PytestRunner, RunOutcome
from test_harness.core.exception import BaselineFailedError, BaselineTimedOutError, NoTestsRanError
from test_harness.schemas.config import MutationSettings


@st.composite
def junit_reports(draw: st.DrawFn) -> tuple[str, dict[str, str]]:
    names = draw(st.sets(st.from_regex(r'test_[a-z]{1,6}', fullmatch=True), max_size=6))
    outcomes = {
        name: draw(st.sampled_from(('passed', 'failure', 'error', 'skipped')), label=name)
        for name in sorted(names)
    }
    suite = ET.Element('testsuite')
    for name, outcome in outcomes.items():
        case = ET.SubElement(suite, 'testcase', classname='tests.test_sample', name=name)
        if outcome != 'passed':
            ET.SubElement(case, outcome)
    return ET.tostring(suite, encoding='unicode'), outcomes


class TestRunOutcome:
    reports = junit_reports()
    test_ids = st.frozensets(st.sampled_from(('t::a', 't::b', 't::c')))
    some_test_ids = st.frozensets(st.sampled_from(('t::a', 't::b', 't::c')), min_size=1)
    settings = MutationSettings()

    @given(report=reports)
    def test_outcomes_follow_the_report(self, *, report: tuple[str, dict[str, str]]) -> None:
        document, outcomes = report
        outcome = RunOutcome.from_junit(document)
        expected_failed = {
            f'tests.test_sample::{name}'
            for name, result in outcomes.items()
            if result in {'failure', 'error'}
        }
        expected_passed = {
            f'tests.test_sample::{name}' for name, result in outcomes.items() if result == 'passed'
        }
        assert outcome.failed == expected_failed
        assert outcome.passed == expected_passed

    @given(passed=test_ids, failed=test_ids)
    def test_timed_out_baseline_reports_the_timeout(
        self, *, passed: frozenset[str], failed: frozenset[str]
    ) -> None:
        outcome = RunOutcome(passed=passed, failed=failed, timed_out=True)
        problem = outcome.get_baseline_problem(self.settings)
        assert isinstance(problem, BaselineTimedOutError)

    @given(passed=test_ids, failed=some_test_ids)
    def test_failing_baseline_names_the_failures(
        self, *, passed: frozenset[str], failed: frozenset[str]
    ) -> None:
        outcome = RunOutcome(passed=passed - failed, failed=failed)
        problem = outcome.get_baseline_problem(self.settings)
        assert isinstance(problem, BaselineFailedError)

    @given(passed=some_test_ids)
    def test_passing_baseline_has_no_problem(self, *, passed: frozenset[str]) -> None:
        assert RunOutcome(passed=passed).get_baseline_problem(self.settings) is None

    def test_empty_baseline_reports_that_no_tests_ran(self) -> None:
        problem = RunOutcome().get_baseline_problem(self.settings)
        assert isinstance(problem, NoTestsRanError)


class TestPytestRunnerArguments:
    tests = st.lists(st.from_regex(r'tests/test_[a-z]{1,6}\.py', fullmatch=True), min_size=1)
    profiles = st.none() | st.from_regex(r'[a-z]{1,8}', fullmatch=True)

    @given(tests=tests, profile=profiles)
    def test_profile_option_appears_only_when_configured(
        self, *, tests: list[str], profile: str | None
    ) -> None:
        runner = PytestRunner(
            root=Path(),
            settings=MutationSettings(command=('pytest',), hypothesis_profile=profile),
        )
        arguments = runner.argv(tests, Path('report.xml'))
        options = {argument for argument in arguments if argument.startswith('--hypothesis')}
        expected = {f'--hypothesis-profile={profile}'} if profile is not None else set()
        assert options == expected
        assert set(tests) <= set(arguments)
