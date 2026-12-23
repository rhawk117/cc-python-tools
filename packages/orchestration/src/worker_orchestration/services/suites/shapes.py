"""Source code shaped for a property: inverse function pairs and stateful classes.

A round-trip pair is two functions in the same module or class whose names differ by
an inverse word (encode and decode, to and from, dump and load): decoding what was
encoded must give the input back. A state-machine candidate is a class with two or more
public methods that change its own state, by assigning to `self` or by calling a
mutating method such as append or pop on a `self` attribute: the methods are the rules
of a machine, and the class's queries are what its invariant compares with a model.
Shapes that a Hypothesis test already names are skipped.
"""

import ast
from dataclasses import dataclass, field
from itertools import chain
from typing import TYPE_CHECKING, TypeIs

from worker_orchestration.schemas.candidate_rules import CandidateRule
from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.schemas.suite_options import SuiteOptions

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from test_harness.services.idioms.source import FunctionNode

INVERSE_WORDS = (
    ('encode', 'decode'),
    ('serialize', 'deserialize'),
    ('dump', 'load'),
    ('dumps', 'loads'),
    ('pack', 'unpack'),
    ('compress', 'decompress'),
    ('encrypt', 'decrypt'),
    ('marshal', 'unmarshal'),
    ('render', 'parse'),
    ('format', 'parse'),
    ('to', 'from'),
)
MUTATING_METHODS = frozenset({
    'add',
    'append',
    'appendleft',
    'clear',
    'discard',
    'extend',
    'insert',
    'pop',
    'popitem',
    'popleft',
    'remove',
    'setdefault',
    'update',
})
SKIPPED_DECORATORS = frozenset({'property', 'staticmethod', 'classmethod'})


def is_function(node: ast.AST) -> TypeIs[FunctionNode]:
    return isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)


def is_self_attribute(node: ast.AST) -> bool:
    target = node.value if isinstance(node, ast.Subscript) else node
    return (
        isinstance(target, ast.Attribute)
        and isinstance(target.value, ast.Name)
        and target.value.id == 'self'
    )


def changes_self(node: ast.AST) -> bool:
    if isinstance(node, ast.Assign | ast.Delete):
        return any(map(is_self_attribute, node.targets))

    if isinstance(node, ast.AugAssign | ast.AnnAssign):
        return is_self_attribute(node.target)

    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr in MUTATING_METHODS and is_self_attribute(node.func.value)

    return False


def is_public_method(function: FunctionNode) -> bool:
    decorator_names = {ast.unparse(decorator) for decorator in function.decorator_list}
    return not function.name.startswith('_') and decorator_names.isdisjoint(SKIPPED_DECORATORS)


def name_inverse(function_name: str, words: tuple[str, str]) -> str | None:
    word, inverse = words
    name_parts = function_name.split('_')
    if word not in name_parts:
        return None

    name_parts[name_parts.index(word)] = inverse
    return '_'.join(name_parts)


def find_mutators(class_node: ast.ClassDef) -> list[str]:
    methods = filter(is_public_method, filter(is_function, class_node.body))
    return [method.name for method in methods if any(map(changes_self, ast.walk(method)))]


@dataclass(slots=True, kw_only=True, frozen=True)
class DefinitionScope:
    prefix: str
    body: Sequence[ast.stmt]


@dataclass(slots=True, kw_only=True, frozen=True)
class CoveredNames:
    property_names: frozenset[str]
    machine_names: frozenset[str]


@dataclass(slots=True, kw_only=True, frozen=True)
class SourceShapes:
    relative_path: str
    tree: ast.Module
    covered: CoveredNames
    options: SuiteOptions = field(default_factory=SuiteOptions)

    def iter_scopes(self) -> Iterator[DefinitionScope]:
        yield DefinitionScope(prefix='', body=self.tree.body)
        yield from (
            DefinitionScope(prefix=f'{node.name}.', body=node.body)
            for node in self.tree.body
            if isinstance(node, ast.ClassDef)
        )

    def find_round_trips_in(self, scope: DefinitionScope) -> list[FindingDraft]:
        functions = {node.name: node for node in scope.body if is_function(node)}
        pairs = {
            (name, inverse)
            for name in functions
            for words in INVERSE_WORDS
            if (inverse := name_inverse(name, words)) is not None and inverse in functions
        }
        return [
            self.draft_round_trip(scope.prefix, functions[name], inverse)
            for name, inverse in sorted(pairs)
            if not {name, inverse}.issubset(self.covered.property_names)
        ]

    def draft_round_trip(self, prefix: str, function: FunctionNode, inverse: str) -> FindingDraft:
        forward = f'{prefix}{function.name}'
        backward = f'{prefix}{inverse}'
        return FindingDraft(
            source='suite-audit',
            path=self.relative_path,
            line=function.lineno,
            rule=CandidateRule.ROUND_TRIP,
            severity='warning',
            message=f'{backward} should undo {forward}',
            subjects=(forward, backward),
        )

    def find_round_trips(self) -> list[FindingDraft]:
        return list(chain.from_iterable(map(self.find_round_trips_in, self.iter_scopes())))

    def draft_state_machine(
        self, class_node: ast.ClassDef, mutators: Sequence[str]
    ) -> FindingDraft:
        listed = ', '.join(mutators)
        return FindingDraft(
            source='suite-audit',
            path=self.relative_path,
            line=class_node.lineno,
            rule=CandidateRule.STATE_MACHINE,
            severity='warning',
            message=f'{class_node.name} changes state through {listed}',
            subjects=tuple(chain([class_node.name], mutators)),
        )

    def find_state_machines(self) -> list[FindingDraft]:
        classes = (node for node in self.tree.body if isinstance(node, ast.ClassDef))
        return [
            self.draft_state_machine(class_node, mutators)
            for class_node in classes
            if class_node.name not in self.covered.machine_names
            and len(mutators := find_mutators(class_node)) >= self.options.state_machine_size
        ]
