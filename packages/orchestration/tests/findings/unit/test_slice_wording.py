from collections import Counter
from typing import TYPE_CHECKING

import msgspec
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.services.findings.module_location import ModuleLocator
from worker_orchestration.services.findings.planning import FixPlanner
from worker_orchestration.services.findings.slice_wording import SOURCE_BEHAVIOR, TEST_BEHAVIOR
from worker_orchestration.testing.findings import (
    create_record,
    finding_paths,
    open_errors,
)

if TYPE_CHECKING:
    from worker_orchestration.schemas.plans import WorkSlice

checker_sources = st.sampled_from(('python-idioms', 'test-idioms', 'suite-audit'))
read_sources = st.sampled_from(('instructions', 'review'))
judged_draft = FindingDraft(
    source='review',
    path='src/pkg/a.py',
    line=1,
    rule='feature-envy',
    severity='warning',
    message='judged',
)


def plan_one_slice(*drafts: FindingDraft) -> WorkSlice:
    record = create_record(drafts)
    planner = FixPlanner(
        record=record,
        module_locator=ModuleLocator(tracked_paths=frozenset(), test_paths=record.test_paths),
        test_sources={},
    )
    [work_slice] = planner.create_fix_plan(record.findings).slices
    return work_slice


def plan_one_file(path: str, *sources: str) -> WorkSlice:
    drafts = (msgspec.structs.replace(judged_draft, path=path, source=source) for source in sources)
    return plan_one_slice(*drafts)


class TestBehaviorText:
    @given(
        drawn=st.lists(
            st.tuples(
                st.sampled_from(('slice-prefix', 'assert-all-any', 'feature-envy')),
                st.sampled_from(('use a set', 'name the value', 'split the class')),
            ),
            min_size=1,
            max_size=8,
        )
    )
    @example(drawn=[('slice-prefix', 'use a set')] * 2).via('one message repeated')
    @example(drawn=[('slice-prefix', 'use a set'), ('slice-prefix', 'name the value')]).via(
        'messages that differ'
    )
    def test_each_rule_is_named_once_with_its_count_and_distinct_messages(
        self, *, drawn: list[tuple[str, str]]
    ) -> None:
        drafts = (
            msgspec.structs.replace(judged_draft, rule=rule, message=message)
            for rule, message in drawn
        )
        _, *rule_lines = plan_one_slice(*drafts).behavior.splitlines()
        stated = Counter()
        for line in rule_lines:
            heading, _, asked = line.partition(': ')
            stated.update((heading, message) for message in asked.split('; '))
        counts = Counter(rule for rule, _ in drawn)
        assert stated == Counter((f'- {rule} ({counts[rule]})', text) for rule, text in set(drawn))

    @given(path=finding_paths)
    def test_the_behavior_text_opens_with_the_task_of_the_agent(self, *, path: str) -> None:
        work_slice = plan_one_file(path, 'review')
        lead = TEST_BEHAVIOR if work_slice.writes_tests else SOURCE_BEHAVIOR
        assert work_slice.behavior.startswith(f'{lead}\n')


class TestFindingLine:
    @given(write=st.sampled_from(('', 'items.partition(x)')))
    def test_a_suggestion_follows_an_arrow_only_when_there_is_one(self, *, write: str) -> None:
        [line] = plan_one_slice(msgspec.structs.replace(judged_draft, write=write)).findings
        _, _, suggestion = line.partition(' -> ')
        assert suggestion == write

    @given(docs=st.sampled_from(('', 'https://docs.example/rule')))
    def test_docs_close_the_line_in_brackets_only_when_there_are_some(self, *, docs: str) -> None:
        [line] = plan_one_slice(msgspec.structs.replace(judged_draft, docs=docs)).findings
        _, _, tail = line.partition('judged')
        assert tail == (f' ({docs})' if docs else '')

    @given(matched=st.sampled_from(('', 'items[0]')))
    def test_matched_code_is_labeled_only_when_there_is_some(self, *, matched: str) -> None:
        [line] = plan_one_slice(msgspec.structs.replace(judged_draft, matched=matched)).findings
        _, _, tail = line.partition('judged')
        assert tail == (f'; matched: {matched}' if matched else '')


class TestDoneWhen:
    @given(path=finding_paths, source=read_sources)
    def test_a_read_finding_ends_on_a_new_read(self, *, path: str, source: str) -> None:
        done_when = plan_one_file(path, source).done_when
        assert 'new read' in done_when.lower()

    @given(path=finding_paths, source=read_sources)
    def test_a_read_finding_waits_for_no_checker(self, *, path: str, source: str) -> None:
        done_when = plan_one_file(path, source).done_when
        assert 'no longer appear' not in done_when

    @given(path=finding_paths, source=checker_sources)
    def test_a_checker_finding_ends_on_a_rerun(self, *, path: str, source: str) -> None:
        assert 'new read' not in plan_one_file(path, source).done_when.lower()

    @given(draft=open_errors, source=read_sources)
    def test_a_mixed_step_says_both(self, *, draft: FindingDraft, source: str) -> None:
        done_when = plan_one_file(draft.path, draft.source, source).done_when
        said = {text for text in ('no longer appear', 'a new read') if text in done_when}
        assert said == {'no longer appear', 'a new read'}

    @given(
        size=st.integers(min_value=1, max_value=4),
        source=st.one_of(checker_sources, read_sources),
    )
    @example(size=1, source='python-idioms').via('one file')
    @example(size=2, source='python-idioms').via('two files')
    def test_the_wording_is_plural_only_for_several_files(self, *, size: int, source: str) -> None:
        drafts = (
            msgspec.structs.replace(judged_draft, path=f'src/pkg/{number}.py', source=source)
            for number in range(size)
        )
        done_when = plan_one_slice(*drafts).done_when
        plural = {'these files', 'cover them'}
        singular = {'this file', 'cover it'}
        said = {text for text in plural | singular if text in done_when}
        expected = plural if size > 1 else singular
        assert said == expected

    @given(sources=st.sets(checker_sources, min_size=1))
    @example(sources={'python-idioms'}).via('idiom findings')
    @example(sources={'suite-audit'}).via('no idiom findings')
    def test_idiom_check_is_named_only_for_idiom_findings(self, *, sources: set[str]) -> None:
        done_when = plan_one_file('tests/unit/test_a.py', *sources).done_when
        assert ('idiom-check' in done_when) == ('python-idioms' in sources)
