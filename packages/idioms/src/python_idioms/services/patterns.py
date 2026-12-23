"""Turns pattern and example text into syntax trees.

`$NAME` becomes a placeholder that matches one node, or any identifier where Python
expects a name (a function, attribute or `as` target). `$$NAME` becomes a sequence
placeholder that matches the rest of a list (arguments, `**` keywords, statements)
when it is the last element, or every parameter of a `def` or `lambda`. A pattern
holding one expression statement is reduced to that expression so it matches in any
position, and a `$NAME` standing alone as a statement matches any statement.
"""

import ast
import re
from contextlib import contextmanager
from itertools import chain
from typing import TYPE_CHECKING, TypeIs

from python_idioms.core.exception import InvalidSnippetError

if TYPE_CHECKING:
    from collections.abc import Generator

METAVARIABLE = re.compile(r'(?<!\$)\$([A-Z][A-Z0-9_]*)')
SEQUENCE_METAVARIABLE = re.compile(r'\$\$([A-Z][A-Z0-9_]*)')
PLACEHOLDER_PREFIX = 'meta__'
SEQUENCE_PREFIX = 'metaseq__'

type PatternNode = ast.expr | ast.stmt


def find_metavariables(snippet: str) -> set[str]:
    single_names = METAVARIABLE.findall(snippet)
    sequence_names = SEQUENCE_METAVARIABLE.findall(snippet)
    return set(map(str, chain(single_names, sequence_names)))


def replace_metavariables(snippet: str) -> str:
    sequence_snippet = SEQUENCE_METAVARIABLE.sub(rf'{SEQUENCE_PREFIX}\1', snippet)
    return METAVARIABLE.sub(rf'{PLACEHOLDER_PREFIX}\1', sequence_snippet)


def get_metavariable(node: ast.AST) -> str | None:
    marker = node.value if isinstance(node, ast.Expr) else node
    if isinstance(marker, ast.Name) and marker.id.startswith(PLACEHOLDER_PREFIX):
        return marker.id.removeprefix(PLACEHOLDER_PREFIX)

    return None


def get_identifier_metavariable(identifier: str) -> str | None:
    if identifier.startswith(PLACEHOLDER_PREFIX):
        return identifier.removeprefix(PLACEHOLDER_PREFIX)

    return None


def get_parameters_metavariable(node: ast.AST) -> str | None:
    if not isinstance(node, ast.arguments) or len(node.args) != 1:
        return None

    (parameter,) = node.args
    other_parameters = (
        node.posonlyargs,
        node.kwonlyargs,
        node.defaults,
        node.vararg,
        node.kwarg,
    )
    if any(other_parameters) or not parameter.arg.startswith(SEQUENCE_PREFIX):
        return None

    return parameter.arg.removeprefix(SEQUENCE_PREFIX)


def unwrap_sequence_marker(node: object) -> object:
    if isinstance(node, ast.Expr):
        return node.value

    if isinstance(node, ast.keyword) and node.arg is None:
        return node.value

    return node


def get_sequence_metavariable(node: object) -> str | None:
    marker = unwrap_sequence_marker(node)
    if isinstance(marker, ast.Name) and marker.id.startswith(SEQUENCE_PREFIX):
        return marker.id.removeprefix(SEQUENCE_PREFIX)

    return None


def is_pattern_node(node: ast.AST) -> TypeIs[PatternNode]:
    return isinstance(node, ast.expr | ast.stmt)


@contextmanager
def translate_syntax_errors(rule_name: str, snippet: str) -> Generator[None]:
    try:
        yield
    except (SyntaxError, ValueError) as error:
        raise InvalidSnippetError(rule_name=rule_name, snippet=snippet) from error


def compile_pattern(rule_name: str, pattern: str) -> PatternNode:
    with translate_syntax_errors(rule_name, pattern):
        (statement,) = ast.parse(replace_metavariables(pattern)).body

    if isinstance(statement, ast.Expr):
        return statement.value

    return statement


def parse_example(rule_name: str, example: str) -> ast.Module:
    with translate_syntax_errors(rule_name, example):
        return ast.parse(example)
