"""Mutants of one source file: single, plausible faults a test should notice.

Each operator proposes replacements for one field of one AST node; a mutant applies one
proposal and is rendered with ast.unparse, so the mutated file loses comments and
formatting. Decorators, class keywords, annotations and docstrings are never mutated,
since changing them rarely changes behaviour a test can observe.
"""

import ast
from collections import Counter
from dataclasses import dataclass, field, replace
from itertools import islice
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Iterator

    from test_harness.core.interfaces import MutationOperator

type MutantKind = Literal['comparison', 'arithmetic', 'boolean', 'constant', 'return']


@dataclass(slots=True, kw_only=True, frozen=True)
class Replacement:
    field_name: str
    value: object
    description: str


def type_name(node: object) -> str:
    return type(node).__name__


def comparison_swaps() -> dict[type[ast.cmpop], type[ast.cmpop]]:
    return {
        ast.Lt: ast.LtE,
        ast.LtE: ast.Lt,
        ast.Gt: ast.GtE,
        ast.GtE: ast.Gt,
        ast.Eq: ast.NotEq,
        ast.NotEq: ast.Eq,
        ast.In: ast.NotIn,
        ast.NotIn: ast.In,
        ast.Is: ast.IsNot,
        ast.IsNot: ast.Is,
    }


def arithmetic_swaps() -> dict[type[ast.operator], type[ast.operator]]:
    return {
        ast.Add: ast.Sub,
        ast.Sub: ast.Add,
        ast.Mult: ast.FloorDiv,
        ast.FloorDiv: ast.Mult,
        ast.Div: ast.Mult,
        ast.Mod: ast.FloorDiv,
    }


@dataclass(slots=True, kw_only=True, frozen=True)
class ComparisonSwap:
    kind: MutantKind = 'comparison'
    swaps: dict[type[ast.cmpop], type[ast.cmpop]] = field(default_factory=comparison_swaps)

    def propose(self, node: ast.AST) -> Iterator[Replacement]:
        if not isinstance(node, ast.Compare) or len(node.ops) != 1:
            return
        if swapped := self.swaps.get(type(node.ops[0])):
            yield Replacement(
                field_name='ops',
                value=[swapped()],
                description=f'{type_name(node.ops[0])} -> {swapped.__name__}',
            )


@dataclass(slots=True, kw_only=True, frozen=True)
class ArithmeticSwap:
    kind: MutantKind = 'arithmetic'
    swaps: dict[type[ast.operator], type[ast.operator]] = field(default_factory=arithmetic_swaps)

    def propose(self, node: ast.AST) -> Iterator[Replacement]:
        if not isinstance(node, ast.BinOp):
            return
        if swapped := self.swaps.get(type(node.op)):
            yield Replacement(
                field_name='op',
                value=swapped(),
                description=f'{type_name(node.op)} -> {swapped.__name__}',
            )


@dataclass(slots=True, kw_only=True, frozen=True)
class BooleanSwap:
    kind: MutantKind = 'boolean'

    def propose(self, node: ast.AST) -> Iterator[Replacement]:
        if not isinstance(node, ast.BoolOp):
            return
        swapped = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        yield Replacement(
            field_name='op',
            value=swapped,
            description=f'{type_name(node.op)} -> {type_name(swapped)}',
        )


def bumped_constant(value: object) -> object | None:
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    return None


@dataclass(slots=True, kw_only=True, frozen=True)
class ConstantBump:
    kind: MutantKind = 'constant'

    def propose(self, node: ast.AST) -> Iterator[Replacement]:
        if not isinstance(node, ast.Constant):
            return
        if (bumped := bumped_constant(node.value)) is not None:
            yield Replacement(
                field_name='value',
                value=bumped,
                description=f'{node.value!r} -> {bumped!r}',
            )


@dataclass(slots=True, kw_only=True, frozen=True)
class ReturnNone:
    kind: MutantKind = 'return'

    def propose(self, node: ast.AST) -> Iterator[Replacement]:
        if not isinstance(node, ast.Return) or node.value is None:
            return
        returns_none = isinstance(node.value, ast.Constant) and node.value.value is None
        if not returns_none:
            yield Replacement(
                field_name='value',
                value=ast.Constant(value=None),
                description='return value -> return None',
            )


def default_operators() -> tuple[MutationOperator, ...]:
    return (
        ComparisonSwap(),
        ArithmeticSwap(),
        BooleanSwap(),
        ConstantBump(),
        ReturnNone(),
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class MutationSite:
    index: int
    node: ast.AST

    @property
    def line(self) -> int:
        if isinstance(self.node, ast.stmt | ast.expr):
            return self.node.lineno
        return 0


@dataclass(slots=True, kw_only=True, frozen=True)
class Mutant:
    node_index: int
    line: int
    kind: MutantKind
    replacement: Replacement
    source: str
    occurrence: int = 1

    @property
    def label(self) -> str:
        suffix = f' (number {self.occurrence} on this line)' if self.occurrence > 1 else ''
        return f'line {self.line}: {self.replacement.description}{suffix}'


def iter_definition_metadata(node: ast.AST) -> Iterator[ast.AST]:
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        yield from node.decorator_list
    if isinstance(node, ast.ClassDef):
        yield from node.keywords
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.returns:
        yield node.returns


def iter_annotations_and_docstrings(node: ast.AST) -> Iterator[ast.AST]:
    if isinstance(node, ast.AnnAssign | ast.arg) and node.annotation:
        yield node.annotation
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        yield node.value


def iter_skipped_roots(tree: ast.Module) -> Iterator[ast.AST]:
    for node in ast.walk(tree):
        yield from iter_definition_metadata(node)
        yield from iter_annotations_and_docstrings(node)


@dataclass(slots=True, kw_only=True, frozen=True)
class MutantGenerator:
    source: str
    function_name: str | None = None
    operators: tuple[MutationOperator, ...] = field(default_factory=default_operators)

    def iter_mutants(self) -> Iterator[Mutant]:
        seen = Counter[str]()
        for mutant in self.iter_unnumbered_mutants():
            seen[mutant.label] += 1
            yield replace(mutant, occurrence=seen[mutant.label])

    def iter_unnumbered_mutants(self) -> Iterator[Mutant]:
        tree = ast.parse(self.source)
        targets = self.target_node_ids(tree)
        for index, node in enumerate(ast.walk(tree)):
            if id(node) not in targets:
                continue
            site = MutationSite(index=index, node=node)
            for operator in self.operators:
                yield from self.mutate(site, operator)

    def target_node_ids(self, tree: ast.Module) -> set[int]:
        skipped = {id(inner) for root in iter_skipped_roots(tree) for inner in ast.walk(root)}
        scopes = [tree] if self.function_name is None else self.named_functions(tree)
        reachable = {id(node) for scope in scopes for node in ast.walk(scope)}
        return reachable - skipped

    def named_functions(self, tree: ast.Module) -> list[ast.AST]:
        return [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name == self.function_name
        ]

    def mutate(self, site: MutationSite, operator: MutationOperator) -> Iterator[Mutant]:
        for replacement in operator.propose(site.node):
            yield Mutant(
                node_index=site.index,
                line=site.line,
                kind=operator.kind,
                replacement=replacement,
                source=self.render(site.index, replacement),
            )

    def render(self, index: int, replacement: Replacement) -> str:
        tree = ast.parse(self.source)
        target = next(islice(ast.walk(tree), index, None))
        setattr(target, replacement.field_name, replacement.value)
        return ast.unparse(ast.fix_missing_locations(tree))
