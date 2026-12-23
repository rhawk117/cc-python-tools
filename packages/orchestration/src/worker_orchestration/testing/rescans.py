"""Test support for rescans: saved records, the rescans of them and how to read both.

`rescans` pairs a judged record, with gaps in its numbers and some findings picked,
with a scan of some paths while other paths were deleted. A record whose `last_number`
is 0 was saved before that field existed. The strategies draw from few paths, rules,
matched codes and lines, so identical findings and shared lines are common.

Copies are findings that share source, file, rule and matched code. `identify` returns
those four, and `describe` returns everything a scan reports about a finding.
`move_copies` gives each checker finding its line after an edit that only moved code:
copies keep their line order, and copies that shared a line still do.
`map_places` holds the line and judgment of each checker finding by number, and
`place_occurrences` says where each recorded judgment belongs after such an edit.
`create_draft` is what a rescan reports for a finding that now sits on another line,
and `create_choice_merge` is an empty rescan of an empty record, each under its own
conventions choice.

`moved_lines` holds no line of `old_lines`, so nothing pairs by line. In
`indistinct_rescans` the count does not say which judgment goes where: the group grew,
or it shrank and its judgments differ. In `agreeing_rescans` all copies moved under one
judgment in a group that did not grow. In `overlapping_rescans` copies on distinct
lines, each with its own reason, form a group that changed size. Imported by the
findings tests.
"""

from operator import attrgetter
from typing import TYPE_CHECKING

import msgspec
from hypothesis import strategies as st

from worker_orchestration.schemas.findings import FindingDraft, FindingsRecord
from worker_orchestration.services.findings.merging import RescanMerge
from worker_orchestration.testing.findings import create_record

if TYPE_CHECKING:
    from collections.abc import Iterable
    from collections.abc import Set as AbstractSet

    from worker_orchestration.schemas.findings import Finding
    from worker_orchestration.schemas.plans import ConventionChoice

checker_sources = ('python-idioms', 'test-idioms', 'suite-audit')
reader_sources = ('instructions', 'review')
scan_paths = ('src/pkg/a.py', 'src/pkg/b.py', 'tests/unit/test_a.py')
reasons = ('kept for now', 'not worth it')
judgments = st.one_of(st.just(('open', '')), st.tuples(st.just('leave'), st.sampled_from(reasons)))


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


@st.composite
def judged_records(draw: st.DrawFn) -> FindingsRecord:
    drafts = draw(st.lists(st.one_of(checker_drafts, reader_drafts), max_size=10))
    numbered = create_record(drafts).findings
    findings = []
    for finding in numbered:
        if draw(st.booleans()):
            verdict, reason = draw(judgments)
            findings.append(msgspec.structs.replace(finding, verdict=verdict, reason=reason))

    numbers = [finding.number for finding in findings]
    last_number = draw(st.one_of(st.just(0), st.just(len(numbered) + 1)))
    picked = draw(st.sets(st.sampled_from(numbers))) if numbers else set()
    governed_paths = st.lists(st.sampled_from(scan_paths), min_size=1, unique=True)
    return FindingsRecord(
        scope=tuple(draw(st.sets(st.sampled_from(scan_paths)))),
        test_paths=frozenset(draw(st.sets(st.sampled_from(scan_paths)))),
        instruction_files=draw(
            st.dictionaries(st.sampled_from(('AGENTS.md', 'CLAUDE.md')), governed_paths)
        ),
        findings=tuple(findings),
        picked=tuple(sorted(picked)),
        last_number=last_number,
    )


@st.composite
def rescanned_records(draw: st.DrawFn, scope: AbstractSet[str]) -> FindingsRecord:
    if not scope:
        return FindingsRecord(scope=(), test_paths=frozenset(), instruction_files={})

    paths = sorted(scope)
    drafts = draw(st.lists(build_scan_drafts(checker_sources, paths), max_size=8))
    return msgspec.structs.replace(
        create_record(drafts),
        scope=tuple(paths),
        test_paths=frozenset(draw(st.sets(st.sampled_from(paths)))),
        instruction_files=draw(st.dictionaries(st.just('AGENTS.md'), st.just(tuple(paths)))),
    )


@st.composite
def rescans(draw: st.DrawFn) -> RescanMerge:
    previous = draw(judged_records())
    scope = draw(st.sets(st.sampled_from(scan_paths)))
    unscanned = sorted(set(scan_paths) - scope)
    missing_paths = draw(st.sets(st.sampled_from(unscanned))) if unscanned else set()
    rescanned = draw(rescanned_records(scope))
    return RescanMerge(
        previous=previous, rescanned=rescanned, missing_paths=frozenset(missing_paths)
    )


def identify(finding: Finding | FindingDraft) -> tuple[str, str, str, str]:
    return (finding.source, finding.path, finding.rule, finding.matched)


def move_copies(findings: Iterable[Finding], data: st.DataObject) -> list[tuple[Finding, int]]:
    checked = [finding for finding in findings if finding.source in checker_sources]
    moved: list[tuple[Finding, int]] = []
    for identity in sorted(set(map(identify, checked))):
        copies = [finding for finding in checked if identify(finding) == identity]
        old = sorted({finding.line for finding in copies})
        lines = st.lists(moved_to, min_size=len(old), max_size=len(old), unique=True)
        new = dict(zip(old, sorted(data.draw(lines)), strict=True))
        moved.extend((finding, new[finding.line]) for finding in copies)

    return moved


def describe(finding: Finding) -> tuple[object, ...]:
    reported = (finding.line, finding.severity, finding.message, finding.write, finding.docs)
    return (*identify(finding), *reported, tuple(finding.subjects))


def map_places(findings: Iterable[Finding]) -> dict[int, tuple[int, str, str]]:
    return {
        item.number: (item.line, item.verdict, item.reason)
        for item in findings
        if item.source in checker_sources
    }


def place_occurrences(
    findings: Iterable[Finding], code: Iterable[FindingDraft]
) -> dict[int, tuple[int, str, str]]:
    checked = [item for item in findings if item.source in checker_sources]
    recorded = sorted(sorted(checked, key=attrgetter('line', 'number')), key=identify)
    written = sorted(sorted(code, key=attrgetter('line')), key=identify)
    return {
        before.number: (after.line, before.verdict, before.reason)
        for before, after in zip(recorded, written, strict=True)
    }


def create_draft(finding: Finding, line: int) -> FindingDraft:
    draft = msgspec.convert(finding, FindingDraft, from_attributes=True)
    return msgspec.structs.replace(draft, line=line)


def create_choice_merge(
    recorded: ConventionChoice | None, requested: ConventionChoice | None
) -> RescanMerge:
    empty = create_record([])
    return RescanMerge(
        previous=msgspec.structs.replace(empty, conventions=recorded),
        rescanned=msgspec.structs.replace(empty, conventions=requested),
        missing_paths=frozenset(),
    )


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


old_lines = st.integers(min_value=1, max_value=12)
moved_lines = st.integers(min_value=13, max_value=24)
moved_to = st.integers(min_value=1, max_value=30)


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
