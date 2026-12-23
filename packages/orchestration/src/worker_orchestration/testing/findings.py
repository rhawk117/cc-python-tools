"""Test support for findings: strategies for drafts, records and copy rescans.

Every record from `findings_records` holds at least one open error-level finding, so
selections by kind always have something to pick. `build_scan_drafts` draws from few
paths, rules, matched codes and lines.

Copies are findings that share source, file, rule and matched code. `moved_lines` holds
no line of `old_lines`, so nothing pairs by line. In `indistinct_rescans` the count does
not say which judgment goes where: the group grew, or it shrank and its judgments differ.
In `agreeing_rescans` all copies moved under one judgment in a group that did not grow.
In `overlapping_rescans` copies on distinct lines, each with its own reason, form a group
that changed size. Imported by the findings and suite tests.
"""

from functools import reduce
from itertools import chain
from typing import TYPE_CHECKING

import msgspec
from hypothesis import strategies as st

from worker_orchestration.schemas.findings import FindingDraft, FindingsRecord
from worker_orchestration.services.findings.merging import RescanMerge

if TYPE_CHECKING:
    from collections.abc import Iterable

rule_names = st.sampled_from(('slice-prefix', 'no-parametrize', 'assert-all-any'))
finding_paths = st.sampled_from(('src/pkg/a.py', 'src/pkg/b.py', 'tests/unit/test_a.py'))

finding_drafts = st.builds(
    FindingDraft,
    source=st.sampled_from(('python-idioms', 'test-idioms', 'instructions', 'review')),
    path=finding_paths,
    line=st.integers(min_value=1, max_value=500),
    rule=rule_names,
    severity=st.sampled_from(('error', 'warning')),
    message=st.just('found by the strategy'),
)
open_errors = st.builds(
    FindingDraft,
    source=st.just('test-idioms'),
    path=finding_paths,
    line=st.integers(min_value=1, max_value=500),
    rule=rule_names,
    severity=st.just('error'),
    message=st.just('always open'),
)

checker_sources = ('python-idioms', 'test-idioms', 'suite-audit')
reader_sources = ('instructions', 'review')
scan_paths = ('src/pkg/a.py', 'src/pkg/b.py', 'tests/unit/test_a.py')
reasons = ('kept for now', 'not worth it')
judgments = st.one_of(st.just(('open', '')), st.tuples(st.just('leave'), st.sampled_from(reasons)))
old_lines = st.integers(min_value=1, max_value=12)
moved_lines = st.integers(min_value=13, max_value=24)


def build_scan_drafts(
    sources: tuple[str, ...], paths: Iterable[str] = scan_paths
) -> st.SearchStrategy[FindingDraft]:
    return st.builds(
        FindingDraft,
        source=st.sampled_from(sources),
        path=st.sampled_from(sorted(paths)),
        line=st.integers(min_value=1, max_value=8),
        rule=st.sampled_from(('slice-prefix', 'assert-all-any')),
        severity=st.sampled_from(('error', 'warning')),
        message=st.sampled_from(('found', 'found again')),
        matched=st.sampled_from(('', 'x = 1')),
        subjects=st.sampled_from(((), ('take_last',))),
    )


checker_drafts = build_scan_drafts(checker_sources)
reader_drafts = build_scan_drafts(reader_sources)


def create_record(drafts: Iterable[FindingDraft]) -> FindingsRecord:
    empty_record = FindingsRecord(
        scope=('src/pkg/a.py', 'src/pkg/b.py', 'tests/unit/test_a.py'),
        test_paths=frozenset({'tests/unit/test_a.py'}),
        instruction_files={},
    )
    return reduce(FindingsRecord.add_draft, drafts, empty_record)


@st.composite
def findings_records(draw: st.DrawFn) -> FindingsRecord:
    first_draft = draw(open_errors)
    other_drafts = draw(st.lists(finding_drafts, max_size=12))
    record = create_record(chain([first_draft], other_drafts))
    later_numbers = sorted(record.numbers.difference({1}))
    if not later_numbers:
        return record

    set_aside_numbers = draw(st.sets(st.sampled_from(later_numbers)))
    return record.set_aside(set_aside_numbers, 'set aside by the strategy')


def create_copies(lines: Iterable[int]) -> FindingsRecord:
    return create_record(
        FindingDraft(
            source='test-idioms',
            path='tests/unit/test_a.py',
            line=line,
            rule='assert-all-any',
            severity='error',
            message='identical copy',
        )
        for line in lines
    )


def judge_findings(record: FindingsRecord, judged: Iterable[tuple[str, str]]) -> FindingsRecord:
    findings = tuple(
        msgspec.structs.replace(finding, verdict=verdict, reason=reason)
        for finding, (verdict, reason) in zip(record.findings, judged, strict=True)
    )
    return msgspec.structs.replace(record, findings=findings)


def create_copy_rescan(previous: FindingsRecord, lines: Iterable[int]) -> RescanMerge:
    return RescanMerge(previous=previous, rescanned=create_copies(lines), missing_paths=frozenset())


@st.composite
def indistinct_rescans(draw: st.DrawFn) -> RescanMerge:
    lines = draw(st.lists(old_lines, min_size=2, max_size=5, unique=True))
    count = len(lines)
    judged = draw(st.lists(judgments, min_size=count, max_size=count))
    grew = draw(st.booleans())
    if not grew:
        judged[:2] = [('open', ''), ('leave', draw(st.sampled_from(reasons)))]

    sizes = (count + 1, count + 3) if grew else (1, count - 1)
    new_lines = draw(st.lists(moved_lines, min_size=sizes[0], max_size=sizes[1], unique=True))
    return create_copy_rescan(judge_findings(create_copies(lines), judged), new_lines)


@st.composite
def agreeing_rescans(draw: st.DrawFn) -> RescanMerge:
    lines = draw(st.lists(old_lines, min_size=1, max_size=5, unique=True))
    judged = [draw(judgments)] * len(lines)
    new_lines = draw(st.lists(moved_lines, min_size=1, max_size=len(lines), unique=True))
    return create_copy_rescan(judge_findings(create_copies(lines), judged), new_lines)


@st.composite
def overlapping_rescans(draw: st.DrawFn) -> RescanMerge:
    lines = draw(st.lists(old_lines, min_size=1, max_size=5, unique=True))
    judged = [('leave', f'reason for line {line}') for line in lines]
    size = draw(st.sampled_from([size for size in range(1, 8) if size != len(lines)]))
    new_lines = draw(st.lists(old_lines, min_size=size, max_size=size, unique=True))
    return create_copy_rescan(judge_findings(create_copies(lines), judged), new_lines)
