"""Structural matching of compiled patterns against Python syntax trees.

A metavariable matches any node and binds it; a repeated metavariable matches only a
node structurally equal to its first binding, ignoring load and store context. A
trailing sequence metavariable binds the rest of its list, possibly empty.
"""

import ast
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING, Self

from python_idioms.schemas.reports import FindingReport
from python_idioms.services.patterns import (
    METAVARIABLE,
    SEQUENCE_METAVARIABLE,
    compile_pattern,
    get_identifier_metavariable,
    get_metavariable,
    get_parameters_metavariable,
    get_sequence_metavariable,
    is_pattern_node,
)

if TYPE_CHECKING:
    import re
    from collections.abc import Iterable, Iterator, Sequence
    from pathlib import Path

    from python_idioms.schemas.domain import IdiomRule
    from python_idioms.services.patterns import (
        PatternNode,
    )

type Bindings = dict[str, ast.AST]
type SequenceBindings = dict[str, list[object]]


def render_bound_node(node: object) -> str:
    if isinstance(node, ast.AST):
        return ast.unparse(node)

    return str(node)


@dataclass(slots=True, kw_only=True, frozen=True)
class PatternMatcher:
    bindings: Bindings = field(default_factory=dict)
    sequence_bindings: SequenceBindings = field(default_factory=dict)

    def bind(self, metavariable: str, node: ast.AST) -> bool:
        if bound_node := self.bindings.get(metavariable):
            return self.matches_node(bound_node, node)

        self.bindings[metavariable] = node
        return True

    def bind_sequence(self, metavariable: str, nodes: list[object]) -> bool:
        if (bound_nodes := self.sequence_bindings.get(metavariable)) is not None:
            return self.matches_exact_sequence(bound_nodes, nodes)

        self.sequence_bindings[metavariable] = nodes
        return True

    def matches_node(self, pattern: ast.AST, node: ast.AST) -> bool:
        if (metavariable := get_metavariable(pattern)) is not None:
            return self.bind(metavariable, node)

        if (parameters := get_parameters_metavariable(pattern)) is not None:
            return isinstance(node, ast.arguments) and self.bind_sequence(parameters, [node])

        if type(pattern) is not type(node):
            return False

        compared_fields = (name for name, _ in ast.iter_fields(pattern) if name != 'ctx')
        return all(self.matches_field(pattern, node, name) for name in compared_fields)

    def matches_field(self, pattern: ast.AST, node: ast.AST, name: str) -> bool:
        return self.matches_value(getattr(pattern, name), getattr(node, name))

    def matches_value(self, pattern_value: object, node_value: object) -> bool:
        if isinstance(pattern_value, ast.AST):
            return isinstance(node_value, ast.AST) and self.matches_node(pattern_value, node_value)

        if isinstance(pattern_value, list):
            return isinstance(node_value, list) and self.matches_sequence(
                list(pattern_value), list(node_value)
            )

        if isinstance(pattern_value, str) and (
            (identifier := get_identifier_metavariable(pattern_value)) is not None
        ):
            return isinstance(node_value, str) and self.bind(identifier, ast.Name(node_value))

        return type(pattern_value) is type(node_value) and pattern_value == node_value

    def matches_sequence(self, pattern_values: list[object], node_values: list[object]) -> bool:
        last_pattern = next(reversed(pattern_values), None)
        if (sequence_metavariable := get_sequence_metavariable(last_pattern)) is not None:
            *fixed_patterns, _ = pattern_values
            return self.matches_open_sequence(fixed_patterns, node_values, sequence_metavariable)

        return self.matches_exact_sequence(pattern_values, node_values)

    def matches_exact_sequence(
        self, pattern_values: Sequence[object], node_values: Sequence[object]
    ) -> bool:
        if len(pattern_values) != len(node_values):
            return False

        return all(map(self.matches_value, pattern_values, node_values, strict=True))

    def matches_open_sequence(
        self, fixed_patterns: list[object], node_values: list[object], metavariable: str
    ) -> bool:
        fixed_count = len(fixed_patterns)
        if len(node_values) < fixed_count:
            return False

        fixed_nodes, rest_nodes = node_values[:fixed_count], node_values[fixed_count:]
        fixed_match = self.matches_exact_sequence(fixed_patterns, fixed_nodes)
        return fixed_match and self.bind_sequence(metavariable, rest_nodes)


@dataclass(slots=True, kw_only=True, frozen=True)
class Finding:
    rule: IdiomRule
    node: PatternNode
    pattern_matcher: PatternMatcher

    def render_metavariable(self, metavariable: re.Match[str]) -> str:
        return ast.unparse(self.pattern_matcher.bindings[metavariable.group(1)])

    def render_sequence_metavariable(self, metavariable: re.Match[str]) -> str:
        bound_nodes = self.pattern_matcher.sequence_bindings[metavariable.group(1)]
        return ', '.join(map(render_bound_node, bound_nodes))

    def render_rule_text(self, rule_text: str) -> str:
        sequence_text = SEQUENCE_METAVARIABLE.sub(self.render_sequence_metavariable, rule_text)
        return METAVARIABLE.sub(self.render_metavariable, sequence_text)

    def create_report(self, source_path: Path, source_text: str) -> FindingReport:
        matched = ast.get_source_segment(source_text, self.node) or ast.unparse(self.node)
        end_line = self.node.end_lineno or self.node.lineno
        end_column = self.node.end_col_offset or self.node.col_offset
        return FindingReport(
            path=str(source_path),
            line=self.node.lineno,
            column=self.node.col_offset + 1,
            end_line=end_line,
            end_column=end_column + 1,
            rule=self.rule.name,
            category=self.rule.category,
            severity=self.rule.severity,
            intent=self.render_rule_text(self.rule.intent),
            matched=matched,
            write=self.render_rule_text(self.rule.write),
            docs=self.rule.docs,
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class CompiledPattern:
    rule: IdiomRule
    pattern: PatternNode

    def find_match(self, node: PatternNode) -> Finding | None:
        pattern_matcher = PatternMatcher()
        if not pattern_matcher.matches_node(self.pattern, node):
            return None

        return Finding(rule=self.rule, node=node, pattern_matcher=pattern_matcher)


type PatternTable = defaultdict[type[ast.AST], list[CompiledPattern]]


def create_pattern_table() -> PatternTable:
    return defaultdict(list)


def compile_rule(rule: IdiomRule) -> list[CompiledPattern]:
    patterns = (compile_pattern(rule.name, pattern) for pattern in rule.match.patterns)
    return [CompiledPattern(rule=rule, pattern=pattern) for pattern in patterns]


@dataclass(slots=True, kw_only=True, frozen=True)
class IdiomIndex:
    patterns_by_type: PatternTable = field(default_factory=create_pattern_table)

    def mount(self, rules: Iterable[IdiomRule]) -> Self:
        for compiled_pattern in chain.from_iterable(map(compile_rule, rules)):
            self.patterns_by_type[type(compiled_pattern.pattern)].append(compiled_pattern)
        return self

    def find_node_findings(self, node: PatternNode) -> Iterator[Finding]:
        compiled_patterns = self.patterns_by_type.get(type(node), [])
        return filter(None, (pattern.find_match(node) for pattern in compiled_patterns))

    def find_findings(self, tree: ast.AST) -> list[Finding]:
        pattern_nodes = filter(is_pattern_node, ast.walk(tree))
        findings = chain.from_iterable(map(self.find_node_findings, pattern_nodes))
        return sorted(findings, key=attrgetter('node.lineno', 'node.col_offset'))
