"""Comments read from tokens and docstrings read from the tree, each with its owner."""

import ast
import io
import tokenize
from dataclasses import dataclass
from operator import attrgetter
from types import MappingProxyType
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.facts import Fact
from python_facts_mcp.schemas.module_records import Comment, Docstring
from python_facts_mcp.services.facts.traversal import qualified_name, symbol_of, walk_with_ancestors
from python_facts_mcp.services.parsing.syntax import DEFINITION_TYPES

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from python_facts_mcp.core.interfaces import FactCollector, NodeDetector
    from python_facts_mcp.schemas.facts import AncestorChain
    from python_facts_mcp.schemas.module_records import DocstringOwner
    from python_facts_mcp.schemas.sources import ParsedModule
    from python_facts_mcp.services.parsing.syntax import FunctionDefinition

type Documented = ast.Module | ast.ClassDef | FunctionDefinition

DOCSTRING_OWNERS: Mapping[type[Documented], DocstringOwner] = MappingProxyType({
    ast.Module: 'module',
    ast.ClassDef: 'class',
    ast.FunctionDef: 'function',
    ast.AsyncFunctionDef: 'function',
})
DOCUMENTED_TYPES = tuple(DOCSTRING_OWNERS)


@dataclass(slots=True, kw_only=True, frozen=True)
class SymbolSpan:
    symbol: str
    first_line: int
    last_line: int

    def contains(self, line: int) -> bool:
        return self.first_line <= line <= self.last_line


def symbol_spans(tree: ast.Module) -> Iterator[SymbolSpan]:
    for node, ancestors in walk_with_ancestors(tree):
        if isinstance(node, DEFINITION_TYPES):
            symbol = qualified_name(node, ancestors)
            last_line = node.end_lineno or node.lineno
            yield SymbolSpan(symbol=symbol, first_line=node.lineno, last_line=last_line)


def symbol_at_line(spans: tuple[SymbolSpan, ...], line: int) -> str | None:
    containing = (span for span in spans if span.contains(line))
    innermost = max(containing, key=attrgetter('first_line'), default=None)
    if innermost is None:
        return None

    return innermost.symbol


def comment_tokens(text: str) -> Iterator[tokenize.TokenInfo]:
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    return (token for token in tokens if token.type == tokenize.COMMENT)


def observe_comment(token: tokenize.TokenInfo, spans: tuple[SymbolSpan, ...]) -> Fact:
    line = token.start[0]
    detail = Comment(text=token.string.removeprefix('#').strip())
    return Fact(line=line, symbol=symbol_at_line(spans, line), detail=detail)


def docstring_of(owner: Documented) -> ast.Expr | None:
    first = next(iter(owner.body), None)
    if not isinstance(first, ast.Expr) or not isinstance(first.value, ast.Constant):
        return None

    if not isinstance(first.value.value, str):
        return None

    return first


@dataclass(slots=True, kw_only=True, frozen=True)
class DocstringDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, DOCUMENTED_TYPES):
            return

        if docstring := docstring_of(node):
            detail = Docstring(owner=DOCSTRING_OWNERS[type(node)])
            yield Fact(line=docstring.lineno, symbol=symbol_of(node, ancestors), detail=detail)


@dataclass(slots=True, kw_only=True, frozen=True)
class CommentCollector:
    def collect(self, module: ParsedModule) -> Iterator[Fact]:
        spans = tuple(symbol_spans(module.tree))
        comments = comment_tokens(module.source.text)
        return (observe_comment(token, spans) for token in comments)


def create_docstring_detectors() -> tuple[NodeDetector, ...]:
    return (DocstringDetector(),)


def create_comment_collectors() -> tuple[FactCollector, ...]:
    return (CommentCollector(),)
