"""Layered symbol matching: exact and segment-prefix hits, then labeled approximations."""

from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING, Literal

from rapidfuzz import fuzz, process, utils

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from python_docs_mcp.schemas.domain_types import DocumentationUrl, SymbolIndex
    from python_docs_mcp.schemas.settings import Settings

SEGMENT_SEPARATORS = str.maketrans('._', '  ')


type MatchTier = Literal['exact', 'prefix', 'approximate']
type SymbolRank = tuple[bool, bool, int, str]


@dataclass(frozen=True, slots=True, kw_only=True)
class SymbolMatch:
    name: str
    kind: str
    source_url: DocumentationUrl
    match: MatchTier


@dataclass(frozen=True, slots=True, kw_only=True)
class MatchOptions:
    cutoff: float
    limit: int

    @property
    def probe_limit(self) -> int:
        return self.limit + 1


def create_match_options(settings: Settings) -> MatchOptions:
    return MatchOptions(cutoff=settings.fuzzy_score_cutoff, limit=settings.fuzzy_match_limit)


@dataclass(frozen=True, slots=True, kw_only=True)
class MatchResult:
    matches: list[SymbolMatch]
    truncated: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class SymbolCatalog:
    index: SymbolIndex
    segments: Mapping[str, tuple[str, ...]]
    fuzzy_keys: Mapping[str, str]
    namespaces: frozenset[str]


def name_segments(text: str) -> tuple[str, ...]:
    return tuple(text.casefold().translate(SEGMENT_SEPARATORS).split())


def dotted_scopes(name: str) -> Iterator[str]:
    parts = name.casefold().split('.')
    return ('.'.join(parts[:end]) for end in range(len(parts) - 1, 0, -1))


def catalog_symbols(index: SymbolIndex) -> SymbolCatalog:
    names = index.symbols.keys()
    return SymbolCatalog(
        index=index,
        segments={name: name_segments(name) for name in names},
        fuzzy_keys={name: utils.default_process(name) for name in names},
        namespaces=frozenset(chain.from_iterable(map(dotted_scopes, names))),
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class NameRanker:
    folded_query: str

    def rank_name(self, name: str) -> SymbolRank:
        folded = name.casefold()
        not_exact_match = folded != self.folded_query
        not_prefix_match = not folded.startswith(self.folded_query)
        return not_exact_match, not_prefix_match, len(name), name


def prefixes_any(token: str, segments: tuple[str, ...]) -> bool:
    return any(segment.startswith(token) for segment in segments)


def covers_query(segments: tuple[str, ...], query_segments: tuple[str, ...]) -> bool:
    return all(prefixes_any(token, segments) for token in query_segments)


def prefix_names(catalog: SymbolCatalog, query_segments: tuple[str, ...]) -> list[str]:
    return [
        name
        for name, segments in catalog.segments.items()
        if covers_query(segments, query_segments)
    ]


def query_forms(query: str) -> list[tuple[str, ...]]:
    segments = name_segments(query)
    if not segments:
        return []
    joined = (''.join(segments),)
    if len(segments) > 1:
        return [segments, joined]
    return [segments]


def precise_names(catalog: SymbolCatalog, query: str) -> list[str]:
    candidates = (prefix_names(catalog, form) for form in query_forms(query))
    found = next((names for names in candidates if names), [])
    name_ranker = NameRanker(folded_query=query.casefold())
    return sorted(found, key=name_ranker.rank_name)


def fuzzy_names(query: str, choices: Mapping[str, str], options: MatchOptions) -> list[str]:
    results = process.extract(
        utils.default_process(query),
        choices,
        scorer=fuzz.WRatio,
        processor=None,
        limit=options.probe_limit,
        score_cutoff=options.cutoff,
    )
    return [name for _, _, name in results]


def member_text(name: str, scope: str) -> str:
    depth = scope.count('.') + 1
    parts = name.split('.', depth)
    if len(parts) <= depth:
        return ''

    return parts[depth]


def scoped_members(catalog: SymbolCatalog, scope: str) -> dict[str, str]:
    prefix = f'{scope}.'
    members = (
        (name, member_text(name, scope))
        for name in catalog.segments
        if name.casefold().startswith(prefix)
    )
    return {name: utils.default_process(member) for name, member in members if '.' not in member}


def symbol_match(catalog: SymbolCatalog, name: str, tier: MatchTier) -> SymbolMatch:
    symbol = catalog.index.symbols[name]
    return SymbolMatch(name=symbol.name, kind=symbol.kind, source_url=symbol.source_url, match=tier)


def precise_tier(name: str, query: str) -> MatchTier:
    if name.casefold() == query.casefold():
        return 'exact'
    return 'prefix'


@dataclass(frozen=True, slots=True, kw_only=True)
class SymbolMatcher:
    catalog: SymbolCatalog
    options: MatchOptions

    def scoped_names(self, query: str) -> list[str]:
        namespaces = self.catalog.namespaces
        scope = next((scope for scope in dotted_scopes(query) if scope in namespaces), None)
        if scope is None:
            return []
        members = scoped_members(self.catalog, scope)
        return fuzzy_names(member_text(query, scope), members, self.options)

    def approximate_names(self, query: str) -> list[str]:
        return self.scoped_names(query) or fuzzy_names(query, self.catalog.fuzzy_keys, self.options)

    def match_symbols(self, query: str) -> MatchResult:
        if names := precise_names(self.catalog, query):
            precise = [
                symbol_match(self.catalog, name, precise_tier(name, query)) for name in names
            ]
            return MatchResult(matches=precise)
        names = self.approximate_names(query)
        approximate = [
            symbol_match(self.catalog, name, 'approximate') for name in names[: self.options.limit]
        ]
        return MatchResult(matches=approximate, truncated=len(names) > self.options.limit)
