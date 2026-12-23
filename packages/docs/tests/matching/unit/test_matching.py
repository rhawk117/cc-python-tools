"""Layered matching: precise tiers first, labeled approximations only as a fallback."""

from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.schemas.version import create_python_version
from python_docs_mcp.schemas.domain_types import DocumentationUrl, Symbol, SymbolIndex
from python_docs_mcp.schemas.settings import Settings
from python_docs_mcp.services.inventory import parse_inventory
from python_docs_mcp.services.matching import (
    MatchOptions,
    SymbolMatcher,
    catalog_symbols,
    create_match_options,
    member_text,
)
from python_docs_mcp.testing.samples import DOCS_VERSION, inventory_bytes

if TYPE_CHECKING:
    from python_docs_mcp.services.matching import (
        MatchResult,
        MatchTier,
        SymbolCatalog,
        SymbolMatch,
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class RankedQuery:
    query: str
    name: str
    tier: MatchTier


EXACT = RankedQuery(query='os.path.join', name='os.path.join', tier='exact')
UPPER_CASE = RankedQuery(query='OS.PATH.JOIN', name='os.path.join', tier='exact')
SPACED_SEGMENTS = RankedQuery(query='path join', name='os.path.join', tier='prefix')
DUNDER = RankedQuery(query='getattr', name='object.__getattr__', tier='prefix')
JOINED = RankedQuery(query='ordered dict', name='collections.OrderedDict', tier='prefix')
SCOPED = RankedQuery(query='os.path.joinpath', name='os.path.join', tier='approximate')
MISSPELLED = RankedQuery(query='defaultdcit', name='collections.defaultdict', tier='approximate')


def create_catalog() -> SymbolCatalog:
    version = create_python_version(DOCS_VERSION)
    assert not isinstance(version, Exception)
    return catalog_symbols(parse_inventory(inventory_bytes(), version, Settings()))


@pytest.fixture
def catalog() -> SymbolCatalog:
    return create_catalog()


def catalog_of_names(names: list[str]) -> SymbolCatalog:
    url = DocumentationUrl(text='https://docs.python.org/3.13/library/x.html')
    symbols = {name: Symbol(name=name, kind='py:function', source_url=url) for name in names}
    return catalog_symbols(SymbolIndex(documentation_version='3.13', symbols=symbols))


class TestMatchSymbols:
    options = create_match_options(Settings())
    ranked_queries = st.sampled_from((
        EXACT,
        UPPER_CASE,
        SPACED_SEGMENTS,
        DUNDER,
        JOINED,
        SCOPED,
        MISSPELLED,
    ))
    hopeless_queries = st.sampled_from(('zzqx', '._.'))

    def first_match(self, query: str) -> SymbolMatch:
        matcher = SymbolMatcher(catalog=create_catalog(), options=self.options)
        return matcher.match_symbols(query).matches[0]

    @given(case=ranked_queries)
    @example(case=EXACT).via('exact')
    @example(case=UPPER_CASE).via('case')
    @example(case=SPACED_SEGMENTS).via('segments')
    @example(case=DUNDER).via('dunder')
    @example(case=JOINED).via('joined')
    @example(case=SCOPED).via('scoped')
    @example(case=MISSPELLED).via('misspelled')
    def test_ranks_the_intended_symbol_first(self, *, case: RankedQuery) -> None:
        first = self.first_match(case.query)
        assert first.name == case.name
        assert first.match == case.tier

    def test_named_tuple_finds_both_spellings(self, catalog: SymbolCatalog) -> None:
        matcher = SymbolMatcher(catalog=catalog, options=self.options)
        names = {match.name for match in matcher.match_symbols('named tuple').matches}
        assert names == {'collections.namedtuple', 'typing.NamedTuple'}

    def test_approximations_never_mix_with_precise_hits(self, catalog: SymbolCatalog) -> None:
        matcher = SymbolMatcher(catalog=catalog, options=self.options)
        tiers = {match.match for match in matcher.match_symbols('json').matches}
        assert 'approximate' not in tiers

    @given(query=hopeless_queries)
    @example(query='zzqx').via('unrelated')
    @example(query='._.').via('separators-only')
    def test_queries_without_a_plausible_match_find_nothing(self, *, query: str) -> None:
        matcher = SymbolMatcher(catalog=create_catalog(), options=self.options)
        assert matcher.match_symbols(query).matches == []


class TestMatchLimit:
    unrelated_query = 'zzqx'
    sizes = st.integers(min_value=0, max_value=30)
    caps = st.integers(min_value=1, max_value=30)

    def match_all(self, size: int, cap: int) -> MatchResult:
        catalog = catalog_of_names([f'pkg.name{index}' for index in range(size)])
        options = MatchOptions(cutoff=0, limit=cap)
        return SymbolMatcher(catalog=catalog, options=options).match_symbols(self.unrelated_query)

    @given(size=sizes, cap=caps)
    def test_matches_never_exceed_the_cap(self, *, size: int, cap: int) -> None:
        result = self.match_all(size, cap)
        assert len(result.matches) == min(size, cap)

    @given(size=sizes, cap=caps)
    def test_truncated_is_true_exactly_when_matches_outnumber_the_cap(
        self, *, size: int, cap: int
    ) -> None:
        assert self.match_all(size, cap).truncated == (size > cap)

    def test_exact_name_stays_first_under_a_tiny_cap(self, catalog: SymbolCatalog) -> None:
        matcher = SymbolMatcher(catalog=catalog, options=MatchOptions(cutoff=80, limit=1))
        result = matcher.match_symbols('os.path.join')
        first = result.matches[0]
        assert first.name == 'os.path.join'
        assert first.match == 'exact'
        assert not result.truncated


class TestScopedNames:
    options = create_match_options(Settings())
    scopes = st.lists(st.text('abcßŉﬁ', min_size=1, max_size=4), min_size=1, max_size=3)
    members = st.text('abcdef', min_size=2, max_size=6)

    def catalog_of(self, name: str) -> SymbolCatalog:
        url = DocumentationUrl(text='https://docs.python.org/3.13/library/x.html')
        symbol = Symbol(name=name, kind='py:function', source_url=url)
        return catalog_symbols(SymbolIndex(documentation_version='3.13', symbols={name: symbol}))

    @given(scope=scopes, member=members)
    def test_casefold_equivalent_scope_finds_the_same_members(
        self, *, scope: list[str], member: str
    ) -> None:
        dotted = '.'.join(scope)
        name = f'{dotted}.{member}'
        catalog = self.catalog_of(name)
        matcher = SymbolMatcher(catalog=catalog, options=self.options)
        original = matcher.scoped_names(name)
        folded = matcher.scoped_names(f'{dotted.casefold()}.{member}')
        assert original == folded == [name]

    @given(scope=scopes, member=st.lists(st.text('abcdef', min_size=1, max_size=4), min_size=1))
    def test_member_text_is_the_text_after_the_scope(
        self, *, scope: list[str], member: list[str]
    ) -> None:
        name = '.'.join(chain(scope, member))
        assert member_text(name, '.'.join(scope).casefold()) == '.'.join(member)
