"""Fact records: the kinds, the field names a client sees and the per-file counts."""

from collections import Counter
from itertools import pairwise
from types import MappingProxyType
from typing import get_args

from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.schemas.facts import (
    Fact,
    FactDetail,
    FactsReport,
    ModuleFacts,
)
from python_facts_mcp.schemas.module_records import TryBlock
from python_facts_mcp.schemas.shape_records import ConstantFlag, DataclassDecorator, ExpressionFlag
from python_facts_mcp.schemas.sources import UnparsableSource

DETAIL_TYPES = get_args(FactDetail.__value__)

details = st.one_of([st.builds(detail_type) for detail_type in DETAIL_TYPES])
facts = st.builds(Fact, line=st.integers(min_value=1), symbol=st.none() | st.text(), detail=details)
module_facts = st.builds(ModuleFacts, facts=st.lists(facts, max_size=8).map(tuple))
unparsable_sources = st.builds(UnparsableSource)
reports = st.builds(
    FactsReport,
    modules=st.lists(module_facts, max_size=3).map(tuple),
    unparsable=st.lists(unparsable_sources, max_size=3).map(tuple),
)


class TestFactDetail:
    fields_by_kind = MappingProxyType({
        'else_branch': frozenset({'statement'}),
        'while_true': frozenset(),
        'break_in_loop': frozenset(),
        'return_in_loop': frozenset(),
        'match_statement': frozenset(),
        'del_statement': frozenset(),
        'try_block': frozenset({'handlers', 'statements_in_try', 'caught'}),
        'exception_base_handler': frozenset({'caught'}),
        'raise_without_cause': frozenset(),
        'staticmethod': frozenset(),
        'classmethod': frozenset({'returns_cls_call'}),
        'private_class': frozenset(),
        'dataclass': frozenset({'frozen', 'slots', 'kw_only'}),
        'protocol': frozenset(),
        'runtime_checkable': frozenset(),
        'abc_base': frozenset(),
        'handwritten_init': frozenset({'statements', 'exception_class'}),
        'post_init': frozenset({'statements'}),
        'classvar': frozenset({'in_dataclass'}),
        'operator_overload': frozenset({'operator'}),
        'function_shape': frozenset({
            'parameters',
            'positional',
            'statements',
            'max_depth',
            'is_async',
            'returns_annotated',
        }),
        'mutable_default': frozenset(),
        'mutable_module_global': frozenset({'name'}),
        'global_statement': frozenset(),
        'module_level_call': frozenset({'call'}),
        'sys_path_mutation': frozenset(),
        'os_environ': frozenset(),
        'lambda_in_collection': frozenset(),
        'inline_annotated': frozenset(),
        'future_annotations': frozenset(),
        'any_annotation': frozenset(),
        'typealias_annotation': frozenset(),
        'comment': frozenset({'text'}),
        'docstring': frozenset({'owner'}),
        'asyncio_gather': frozenset(),
        'asyncio_to_thread': frozenset(),
    })

    def test_every_kind_has_one_record_with_its_field_names(self) -> None:
        declared = Counter(
            (item.model_fields['kind'].default, frozenset(item.model_fields) - {'kind'})
            for item in DETAIL_TYPES
        )

        assert declared == Counter(self.fields_by_kind.items())

    def test_every_record_is_frozen(self) -> None:
        mutable = {item for item in DETAIL_TYPES if not item.model_config.get('frozen')}

        assert mutable == set()

    def test_dataclass_flags_say_which_form_they_take(self) -> None:
        literal = ConstantFlag(value=True)
        written = ExpressionFlag(source='FROZEN')

        dumped = DataclassDecorator(frozen=literal, slots=written, kw_only=literal).model_dump()

        assert dumped == {
            'frozen': {'value': True, 'kind': 'constant'},
            'slots': {'source': 'FROZEN', 'kind': 'expression'},
            'kw_only': {'value': True, 'kind': 'constant'},
            'kind': 'dataclass',
        }


class TestFactDocument:
    def test_detail_carries_its_kind(self) -> None:
        detail = TryBlock(handlers=1, statements_in_try=2, caught=('OSError',))

        dumped = Fact(line=4, symbol='load', detail=detail).model_dump(mode='json')

        assert dumped == {
            'line': 4,
            'symbol': 'load',
            'detail': {
                'handlers': 1,
                'statements_in_try': 2,
                'caught': ['OSError'],
                'kind': 'try_block',
            },
        }

    @given(module=module_facts)
    def test_a_file_group_shows_its_path_lines_facts_and_counts(
        self, *, module: ModuleFacts
    ) -> None:
        assert set(module.model_dump()) == {'path', 'line_count', 'facts', 'counts'}

    @given(module=module_facts)
    def test_counts_tally_the_facts_by_kind(self, *, module: ModuleFacts) -> None:
        kinds = [fact.detail.kind for fact in module.facts]

        assert module.counts == Counter(kinds)

    @given(module=module_facts)
    def test_counts_are_listed_in_kind_order(self, *, module: ModuleFacts) -> None:
        unordered = {pair for pair in pairwise(module.counts) if pair[0] > pair[1]}

        assert unordered == set()

    @given(source=unparsable_sources)
    def test_an_unparsable_file_shows_its_path_line_and_message(
        self, *, source: UnparsableSource
    ) -> None:
        assert set(source.model_dump()) == {'path', 'line', 'message'}

    @given(report=reports)
    def test_a_report_survives_a_json_round_trip(self, *, report: FactsReport) -> None:
        assert FactsReport.model_validate_json(report.model_dump_json()) == report
