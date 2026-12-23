"""Test support for rescans: saved records, the rescans of them and how to read both.

`rescans` pairs a judged record, with gaps in its numbers and some findings picked or
fixed, with a scan of some paths while other paths were deleted. A record whose
`last_number` is 0 was saved before that field existed. The strategies draw from few
paths, rules, matched codes and lines, so identical findings and shared lines are common.
`build_scan_drafts` draws such drafts from the sources and paths it is given, and
`judge_findings` gives each finding of a record a verdict and a reason.

Copies are findings that share source, file, rule and matched code. `identify` returns
those four, and `describe` returns everything a scan reports about a finding.
`move_copies` gives each checker finding its line after an edit that only moved code:
copies keep their line order, and copies that shared a line still do.
`map_places` holds the line and judgment of each checker finding by number, and
`place_occurrences` says where each recorded judgment belongs after such an edit, where
a fixed finding stays on its recorded line. `create_draft` is what a rescan reports for
a finding that now sits on another line, and `create_choice_merge` is an empty rescan
of an empty record, each under its own conventions choice. In `revised_rescans` every
finding has its own identity and the rescan reports each with new details, in another
order. `RescanSteps` holds the edits and judgments of a state machine whose subclass
scans and checks. Imported by the findings tests and by `copy_rescans`.
"""

from operator import attrgetter
from typing import TYPE_CHECKING

import msgspec
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, rule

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
record_judgments = st.one_of(judgments, st.just(('fixed', '')))
moved_to = st.integers(min_value=1, max_value=30)


@st.composite
def judged_records(draw: st.DrawFn) -> FindingsRecord:
    drafts = draw(st.lists(st.one_of(checker_drafts, reader_drafts), max_size=10))
    numbered = create_record(drafts).findings
    findings = []
    for finding in numbered:
        if draw(st.booleans()):
            verdict, reason = draw(record_judgments)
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


def judge_findings(record: FindingsRecord, judged: Iterable[tuple[str, str]]) -> FindingsRecord:
    findings = tuple(
        msgspec.structs.replace(finding, verdict=verdict, reason=reason)
        for finding, (verdict, reason) in zip(record.findings, judged, strict=True)
    )
    return msgspec.structs.replace(record, findings=findings)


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


def describe(finding: Finding | FindingDraft) -> tuple[object, ...]:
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
    unfixed = [item for item in checked if not item.is_fixed]
    recorded = sorted(sorted(unfixed, key=attrgetter('line', 'number')), key=identify)
    written = sorted(sorted(code, key=attrgetter('line')), key=identify)
    return map_places(item for item in checked if item.is_fixed) | {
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


@st.composite
def revised_rescans(draw: st.DrawFn) -> RescanMerge:
    drafts = draw(st.lists(checker_drafts, min_size=1, max_size=8, unique_by=identify))
    recorded = create_record(drafts)
    judged = draw(st.lists(judgments, min_size=len(drafts), max_size=len(drafts)))
    revised = [
        msgspec.structs.replace(
            draft,
            line=draw(moved_to),
            severity=draw(st.sampled_from(('error', 'warning'))),
            message=draw(st.sampled_from(('found', 'reworded'))),
            write=draw(st.sampled_from(('', 'write this'))),
            docs=draw(st.sampled_from(('', 'read this'))),
            subjects=draw(st.sampled_from(((), ('take_first',)))),
        )
        for draft in draw(st.permutations(drafts))
    ]
    return RescanMerge(
        previous=judge_findings(recorded, judged),
        rescanned=msgspec.structs.replace(create_record(revised), scope=scan_paths),
        missing_paths=frozenset(),
    )


class RescanSteps(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.code: list[FindingDraft] = []
        self.record = create_record([])
        self.given_numbers: dict[int, tuple[str, str, str, str]] = {}
        self.judged: dict[int, tuple[str, str]] = {}
        self.fixed: dict[int, Finding] = {}
        self.read_numbers: set[int] = set()
        self.only_moved = True

    @rule(drafts=st.lists(checker_drafts, min_size=1, max_size=4))
    def write_code(self, *, drafts: list[FindingDraft]) -> None:
        self.code.extend(drafts)
        self.only_moved = False

    @rule(data=st.data())
    def move_lines(self, *, data: st.DataObject) -> None:
        numbered = create_record(self.code).findings
        self.code = [create_draft(finding, line) for finding, line in move_copies(numbered, data)]

    @rule()
    def fix_the_highest_numbered_finding(self) -> None:
        if not self.record.findings:
            return

        highest = max(self.record.findings, key=attrgetter('number'))
        self.code = [item for item in self.code if identify(item) != identify(highest)]
        self.only_moved = False

    @rule(data=st.data())
    def record_as_fixed(self, *, data: st.DataObject) -> None:
        if not self.record.findings:
            return

        number = data.draw(st.sampled_from(sorted(self.record.numbers)))
        self.record = self.record.mark_fixed([number])
        self.fixed.update({item.number: item for item in self.record.findings if item.is_fixed})
        self.judged[number] = ('fixed', '')
        self.only_moved = False

    @rule(draft=reader_drafts)
    def record_a_reader_finding(self, *, draft: FindingDraft) -> None:
        self.record = self.record.add_draft(draft)
        self.given_numbers[self.record.last_number] = identify(draft)
        self.read_numbers.add(self.record.last_number)

    @rule(data=st.data(), reason=st.sampled_from(reasons))
    def set_aside(self, *, data: st.DataObject, reason: str) -> None:
        unfixed = sorted(self.record.numbers - self.fixed.keys())
        if not unfixed:
            return

        number = data.draw(st.sampled_from(unfixed))
        self.record = self.record.set_aside([number], reason)
        self.judged[number] = ('leave', reason)
