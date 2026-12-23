"""Comment and docstring facts, their owners, and strings that are neither."""

import ast
import textwrap
from collections import Counter
from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.schemas.module_records import Comment, Docstring
from python_facts_mcp.schemas.sources import ParsedModule, SourceFile
from python_facts_mcp.services.facts.comments import (
    create_comment_collectors,
    create_docstring_detectors,
)
from python_facts_mcp.services.facts.traversal import run_detectors

if TYPE_CHECKING:
    from python_facts_mcp.schemas.facts import Fact, FactDetail

DOCUMENTED = """
'''Module.'''


class Store:
    '''Store.'''

    def save(self):
        '''Save.'''
"""
COMMENTED = """
# top
class Store:
    def save(self):
        return 1  # inside


# bottom
"""
LATE_STRING = """
def save():
    value = 1
    '''Not a docstring.'''
"""


@dataclass(slots=True, kw_only=True, frozen=True)
class KindCase:
    source: str
    expected: tuple[tuple[str, int], ...] = ()


@dataclass(slots=True, kw_only=True, frozen=True)
class DetailCase:
    source: str
    expected: tuple[FactDetail, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class SymbolCase:
    source: str
    expected: frozenset[tuple[int, str | None]]


def collect_text_facts(source: str) -> tuple[Fact, ...]:
    text = textwrap.dedent(source).lstrip()
    module = ParsedModule(source=SourceFile(path='module.py', text=text), tree=ast.parse(text))
    comments = chain.from_iterable(
        collector.collect(module) for collector in create_comment_collectors()
    )
    return (*run_detectors(module.tree, create_docstring_detectors()), *comments)


class TestCommentAndDocstringFacts:
    kind_cases = st.sampled_from((
        KindCase(source='value = 1  # one\n', expected=(('comment', 1),)),
        KindCase(source="value = '# not a comment'\n"),
        KindCase(
            source=DOCUMENTED, expected=(('docstring', 1), ('docstring', 5), ('docstring', 8))
        ),
        KindCase(source=LATE_STRING),
    ))
    detail_cases = st.sampled_from((
        DetailCase(
            source='value = 1  # keep the cache warm\n',
            expected=(Comment(text='keep the cache warm'),),
        ),
        DetailCase(
            source=DOCUMENTED,
            expected=(
                Docstring(owner='module'),
                Docstring(owner='class'),
                Docstring(owner='function'),
            ),
        ),
    ))
    symbol_cases = st.sampled_from((
        SymbolCase(
            source=COMMENTED,
            expected=frozenset({(1, None), (4, 'Store.save'), (7, None)}),
        ),
        SymbolCase(
            source=DOCUMENTED,
            expected=frozenset({(1, None), (5, 'Store'), (8, 'Store.save')}),
        ),
    ))

    @given(case=kind_cases)
    def test_each_kind_fires_on_its_shape_only(self, *, case: KindCase) -> None:
        facts = collect_text_facts(case.source)

        assert Counter((fact.detail.kind, fact.line) for fact in facts) == Counter(case.expected)

    @given(case=detail_cases)
    def test_details_describe_the_text(self, *, case: DetailCase) -> None:
        facts = collect_text_facts(case.source)

        assert Counter(fact.detail for fact in facts) == Counter(case.expected)

    @given(case=symbol_cases)
    def test_symbols_locate_the_text(self, *, case: SymbolCase) -> None:
        facts = collect_text_facts(case.source)

        assert {(fact.line, fact.symbol) for fact in facts} == case.expected
