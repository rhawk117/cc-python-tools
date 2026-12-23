"""The questions that send readers through every test file and source module in the scope.

Files are batched so that small neighbours share a reader. A source file with no function
or class, and a test file with no test, asks nothing and needs no answer. What the scan
already flagged goes along as leads, because the scan sees shapes and a reader sees meaning.
"""

import ast
from dataclasses import dataclass
from operator import attrgetter
from typing import TYPE_CHECKING

from worker_orchestration.schemas.upgrade import ReaderBatch
from worker_orchestration.services.suites.regressions import iter_tests

if TYPE_CHECKING:
    from collections.abc import Iterable

    from worker_orchestration.schemas.findings import Finding, FindingsRecord
    from worker_orchestration.schemas.upgrade import FileKind
    from worker_orchestration.services.suites.examples import SuiteModuleSurvey

TEST_QUESTION = """\
For every test in the files below, what does it call, with which inputs, and what does it assert? \
Then sort the tests under these headings, each as `path:line test_name: why`, and write "none" \
under a heading no test fits:
- Brittle: asserts on a private name, an exact repr or a call count, or patches a function of \
the package under test.
- Weak: would still pass if the code returned a wrong value: no assert, only a type, truth or \
not-None check, or an assert on what a mock was told to return.
- Slow or flaky: sleeps, reads the clock, draws unseeded random values, touches the network, or \
shares state with another test.
- Same rule: tests that differ only in their input values. Name the rule they share.
- Only here: tests that check something no other test in these files checks. Say what."""
SOURCE_QUESTION = """\
For every public function, method and class in the files below, which rules does it state or \
enforce (bounds, rounding, order, errors raised, what stays unchanged), and which test, as \
`path:line`, would fail if that rule broke? Search the test files for callers. Then list under \
these headings, each as `path:line name: detail`, and write "none" under an empty one:
- Unchecked rule: a rule no test would catch breaking.
- Round trip: two functions that undo each other, and any input where they do not.
- State machine: a class whose methods change state and only make sense in sequence. Give the \
state, each method that changes it, the calls each state refuses, what must hold after every \
call, and whether a RuleBasedStateMachine already drives it."""


@dataclass(slots=True, kw_only=True, frozen=True)
class TriageOptions:
    max_files: int = 6
    max_lines: int = 700


@dataclass(slots=True, kw_only=True, frozen=True)
class UnreadFile:
    path: str
    kind: FileKind
    lines: int


def has_definitions(survey: SuiteModuleSurvey) -> bool:
    definitions = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    return any(isinstance(node, definitions) for node in survey.tree.body)


def describe_unread(survey: SuiteModuleSurvey, kind: FileKind) -> UnreadFile | None:
    asks_something = has_definitions(survey)
    if kind == 'tests':
        asks_something = next(iter_tests(survey), None) is not None

    if not asks_something:
        return None

    lines = max((node.end_lineno or 0 for node in survey.tree.body), default=0)
    return UnreadFile(path=survey.relative_path, kind=kind, lines=lines)


def fits_batch(batch: list[UnreadFile], file: UnreadFile, options: TriageOptions) -> bool:
    total_lines = sum(member.lines for member in batch) + file.lines
    return (
        all(member.kind == file.kind for member in batch)
        and len(batch) < options.max_files
        and total_lines <= options.max_lines
    )


def batch_files(files: Iterable[UnreadFile], options: TriageOptions) -> list[ReaderBatch]:
    batches: list[list[UnreadFile]] = []
    for file in sorted(files, key=attrgetter('kind', 'path')):
        if batches and fits_batch(batches[-1], file, options):
            batches[-1].append(file)
            continue

        batches.append([file])
    return [
        ReaderBatch(number=number, kind=batch[0].kind, paths=tuple(item.path for item in batch))
        for number, batch in enumerate(batches, start=1)
    ]


def describe_lead(finding: Finding) -> str:
    return f'- {finding.path}:{finding.line} {finding.rule}: {finding.message}'


def render_question(batch: ReaderBatch, record: FindingsRecord) -> str:
    question = TEST_QUESTION if batch.kind == 'tests' else SOURCE_QUESTION
    lines = [question, '', 'Files:', *(f'- {path}' for path in batch.paths)]
    leads = [
        describe_lead(finding)
        for finding in record.findings
        if finding.is_open and finding.path in batch.paths
    ]
    if leads:
        lines.extend(['', 'A scan flagged these by shape alone. Say for each whether it holds:'])
        lines.extend(leads)

    return '\n'.join([*lines, ''])
