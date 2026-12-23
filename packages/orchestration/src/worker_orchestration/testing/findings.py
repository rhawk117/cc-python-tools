"""Test support for findings: strategies for drafts and records.

Every record from `findings_records` holds at least one open error-level finding, so
selections by kind always have something to pick. `create_record` numbers drafts into a
record of a fixed scope. Imported by the findings and suite tests and by the other
testing modules.
"""

from functools import reduce
from itertools import chain
from typing import TYPE_CHECKING

from hypothesis import strategies as st

from worker_orchestration.schemas.findings import FindingDraft, FindingsRecord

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
