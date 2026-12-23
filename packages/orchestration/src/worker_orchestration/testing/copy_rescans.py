"""Test support for rescans of copies: records of identical findings and their rescans.

Copies are findings that share source, file, rule and matched code. `create_copies`
records one on each line it is given, and `create_copy_rescan` rescans such a record
with copies on other lines. `moved_lines` holds no line of `old_lines`, so nothing
pairs by line. In `indistinct_rescans` the count does not say which judgment goes
where: the group grew, or it shrank and its judgments differ. In `agreeing_rescans`
all copies moved under one judgment in a group that did not grow. In
`overlapping_rescans` copies on distinct lines, each with its own reason, form a group
that changed size. Imported by the findings tests.
"""

from typing import TYPE_CHECKING

from hypothesis import strategies as st

from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.services.findings.merging import RescanMerge
from worker_orchestration.testing.findings import create_record
from worker_orchestration.testing.rescans import judge_findings, judgments, reasons

if TYPE_CHECKING:
    from collections.abc import Iterable

    from worker_orchestration.schemas.findings import FindingsRecord

old_lines = st.integers(min_value=1, max_value=12)
moved_lines = st.integers(min_value=13, max_value=24)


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
