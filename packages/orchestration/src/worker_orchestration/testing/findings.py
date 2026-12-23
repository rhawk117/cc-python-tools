"""Test support for findings: strategies for drafts and records, and files moved in a repository.

Every record from `findings_records` holds at least one open error-level finding, so
selections by kind always have something to pick. `create_record` numbers drafts into a
record of a fixed scope. `describe_module` is the text of a module that yields exactly one
checker finding and shares almost no line with a module of another name, so git can tell
the two apart. `move_files` moves files of a sample repository, in order, and leaves the moves
in the working tree, stages them or commits them. Imported by the findings, workspace and command
tests, the suite tests and the other testing modules.
"""

from functools import reduce
from itertools import chain
from typing import TYPE_CHECKING, Literal

from hypothesis import strategies as st

from worker_orchestration.schemas.findings import FindingDraft, FindingsRecord

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from test_harness.testing.repositories import SampleRepository

type MoveStage = Literal['left', 'staged', 'committed']

move_stages = st.sampled_from(('left', 'staged', 'committed'))
uncommitted_stages = st.sampled_from(('left', 'staged'))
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


def describe_module(name: str) -> str:
    constants = [f'{name.upper()}_{number} = {number}' for number in range(12)]
    body = ['', '', f'def take_{name}_last(parts):', '    return parts[len(parts) - 1]', '']
    return '\n'.join(chain(constants, body))


def move_files(sample: SampleRepository, moves: Mapping[str, str], stage: MoveStage) -> None:
    for source, target in moves.items():
        target_path = sample.root.joinpath(target)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        sample.root.joinpath(source).rename(target_path)

    if stage == 'left':
        return

    index = sample.repository.index
    for source, target in moves.items():
        if source in index:
            index.remove(source)

        index.add(target)

    index.write()
    if stage == 'committed':
        sample.commit_files('move files', {})
