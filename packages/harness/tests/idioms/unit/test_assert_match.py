from dataclasses import dataclass
from operator import attrgetter
from typing import TYPE_CHECKING

from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.testing.sources import count_rule_matches

if TYPE_CHECKING:
    from test_harness.services.idioms.catalog import RuleCatalog


@dataclass(slots=True, kw_only=True, frozen=True)
class OperandCase:
    text: str
    ordered: bool


class TestAssertMatch:
    operands = st.sampled_from((
        OperandCase(text='[value]', ordered=True),
        OperandCase(text='(value,)', ordered=True),
        OperandCase(text='sorted(values)', ordered=True),
        OperandCase(text='list(values)', ordered=True),
        OperandCase(text='[v for v in values]', ordered=True),
        OperandCase(text='{value}', ordered=False),
        OperandCase(text='Counter(values)', ordered=False),
        OperandCase(text='value', ordered=False),
        OperandCase(text='len(values)', ordered=False),
    ))
    ordered_operands = st.sampled_from((
        '[value]',
        '(value,)',
        'sorted(values)',
        'list(values)',
        '[v for v in values]',
    ))
    empty_literals = st.sampled_from(('[]', '()'))
    equality_operators = st.sampled_from(('==', '!='))
    state_methods = st.sampled_from((
        'pop',
        'popleft',
        'append',
        'add',
        'update',
        'write',
    ))
    query_methods = st.sampled_from(('get', 'count', 'index', 'startswith', 'keys'))

    @given(left=operands, right=operands, negated=st.booleans())
    def test_equality_flagged_when_either_side_is_ordered(
        self,
        rule_catalog: RuleCatalog,
        *,
        left: OperandCase,
        right: OperandCase,
        negated: bool,
    ) -> None:
        operator = '!=' if negated else '=='
        source = f'assert {left.text} {operator} {right.text}\n'
        expected = int(left.ordered or right.ordered)
        assert count_rule_matches(rule_catalog, 'assert-sequence-equality', source) == expected

    @given(left=operands, right=operands)
    def test_ordering_comparisons_are_not_equality(
        self, rule_catalog: RuleCatalog, *, left: OperandCase, right: OperandCase
    ) -> None:
        source = f'assert {left.text} < {right.text}\n'
        assert count_rule_matches(rule_catalog, 'assert-sequence-equality', source) == 0

    @given(
        empty=empty_literals,
        other=st.one_of(operands.map(attrgetter('text')), empty_literals),
        operator=equality_operators,
        swapped=st.booleans(),
    )
    @example(empty='[]', other='sorted(values)', operator='==', swapped=False).via('empty list')
    @example(empty='()', other='[value]', operator='!=', swapped=True).via('empty tuple on right')
    def test_equality_with_an_empty_literal_is_not_flagged(
        self,
        rule_catalog: RuleCatalog,
        *,
        empty: str,
        other: str,
        operator: str,
        swapped: bool,
    ) -> None:
        left, right = (other, empty) if swapped else (empty, other)
        source = f'assert {left} {operator} {right}\n'
        assert count_rule_matches(rule_catalog, 'assert-sequence-equality', source) == 0

    @given(
        empty=empty_literals,
        ordered=ordered_operands,
        other=operands.map(attrgetter('text')),
        operator=equality_operators,
        joiner=st.sampled_from(('and', 'or')),
        empty_first=st.booleans(),
    )
    def test_ordered_equality_joined_to_an_empty_one_is_flagged_once(
        self,
        rule_catalog: RuleCatalog,
        *,
        empty: str,
        ordered: str,
        other: str,
        operator: str,
        joiner: str,
        empty_first: bool,
    ) -> None:
        with_empty = f'result {operator} {empty}'
        with_ordered = f'{ordered} {operator} {other}'
        parts = (with_empty, with_ordered) if empty_first else (with_ordered, with_empty)
        source = f'assert {f" {joiner} ".join(parts)}\n'
        assert count_rule_matches(rule_catalog, 'assert-sequence-equality', source) == 1

    @given(method=state_methods)
    def test_state_changing_call_in_assert_is_flagged(
        self, rule_catalog: RuleCatalog, *, method: str
    ) -> None:
        source = f'assert queue.{method}() == 1\n'
        assert count_rule_matches(rule_catalog, 'assert-side-effect', source) == 1

    @given(method=query_methods)
    def test_query_call_in_assert_is_not_flagged(
        self, rule_catalog: RuleCatalog, *, method: str
    ) -> None:
        source = f'assert queue.{method}() == 1\n'
        assert count_rule_matches(rule_catalog, 'assert-side-effect', source) == 0

    @given(name=st.sampled_from(('all', 'any')))
    def test_all_or_any_in_assert_is_flagged(self, rule_catalog: RuleCatalog, *, name: str) -> None:
        source = f'assert {name}(n > 0 for n in values)\n'
        assert count_rule_matches(rule_catalog, 'assert-all-any', source) == 1
