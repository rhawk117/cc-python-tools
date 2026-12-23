"""Tests that state their cases by hand: parametrize tables and clusters of examples.

A parametrize table is a test decorated with pytest.mark.parametrize, or a fixture with
params=. An example cluster is three or more assertions, across one module's tests,
that call the same function with literal arguments and compare its result with a
literal: a case table written as separate asserts. Tests decorated with hypothesis.given
are already properties and are skipped. Names are `Class::method` inside a test class and
`Outer::Inner::method` in nested ones. A mark reaches a test from its own decorators,
its classes' decorators, and `pytestmark` in its module or classes. The kept tests pin fixed
bugs, so no table or cluster includes them.
"""

import ast
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import chain, islice
from typing import TYPE_CHECKING, Self, TypeIs

from test_harness.services.idioms.source import ImportMap

from worker_orchestration.schemas.candidate_rules import CandidateRule
from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.schemas.suite_options import SuiteOptions
from worker_orchestration.services.suites.shapes import is_function

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence
    from pathlib import Path

    from test_harness.services.idioms.source import FunctionNode

PARAMETRIZE = 'pytest.mark.parametrize'
FIXTURE = 'pytest.fixture'
GIVEN = 'hypothesis.given'
REGRESSION = 'pytest.mark.regression'


def is_literal(node: ast.expr) -> bool:
    try:
        ast.literal_eval(node)
    except ValueError, TypeError, SyntaxError, RecursionError:
        return False

    return True


def is_assertion(node: ast.AST) -> TypeIs[ast.Assert]:
    return isinstance(node, ast.Assert)


def is_equality(node: ast.expr) -> bool:
    return isinstance(node, ast.Compare) and list(map(type, node.ops)) == [ast.Eq]


def find_literal_call(assertion: ast.Assert) -> ast.Call | None:
    test = assertion.test
    if not isinstance(test, ast.Compare) or not is_equality(test):
        return None

    [compared] = test.comparators
    calls = [side for side in (test.left, compared) if isinstance(side, ast.Call)]
    if len(calls) != 1 or not any(map(is_literal, (test.left, compared))):
        return None

    [call] = calls
    arguments = list(chain(call.args, (keyword.value for keyword in call.keywords)))
    if not arguments or not all(map(is_literal, arguments)):
        return None

    return call


def count_cases(decorator: ast.expr) -> str:
    arguments = decorator.args if isinstance(decorator, ast.Call) else []
    rows = next(islice(arguments, 1, None), None)
    if isinstance(rows, ast.List | ast.Tuple):
        return str(len(rows.elts))

    return 'an unknown number of'


@dataclass(slots=True, kw_only=True, frozen=True)
class LiteralExample:
    callee: str
    test_name: str
    line: int


def join_owner(owner: str | None, class_name: str) -> str:
    if owner is None:
        return class_name

    return f'{owner}::{class_name}'


def list_mark_expressions(value: ast.expr) -> list[ast.expr]:
    if isinstance(value, ast.List | ast.Tuple):
        return list(value.elts)

    return [value]


def read_pytestmark(body: Sequence[ast.stmt]) -> list[ast.expr]:
    assignments = (
        node
        for node in body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == 'pytestmark' for target in node.targets
        )
    )
    return list(
        chain.from_iterable(list_mark_expressions(assignment.value) for assignment in assignments)
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteFunction:
    node: FunctionNode
    owner: str | None
    inherited_marks: frozenset[str] = frozenset()

    @property
    def name(self) -> str:
        return join_owner(self.owner, self.node.name)


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteModuleSurvey:
    relative_path: str
    tree: ast.Module

    @classmethod
    def parse(cls, source: str, relative_path: str) -> Self | None:
        try:
            tree = ast.parse(source, filename=relative_path)
        except SyntaxError:
            return None

        return cls(relative_path=relative_path, tree=tree)

    @classmethod
    def read(cls, path: Path, relative_path: str) -> Self | None:
        return cls.parse(path.read_text('utf-8'), relative_path)

    @property
    def import_map(self) -> ImportMap:
        return ImportMap.read(self.tree)

    def find_decorator(self, function: FunctionNode, qualified: str) -> ast.expr | None:
        import_map = self.import_map
        return next(
            (
                decorator
                for decorator in function.decorator_list
                if import_map.qualify_decorator(decorator) == qualified
            ),
            None,
        )

    def qualify_marks(self, expressions: Iterable[ast.expr]) -> frozenset[str]:
        import_map = self.import_map
        return frozenset(filter(None, map(import_map.qualify_decorator, expressions)))

    def iter_functions_in(
        self, body: Sequence[ast.stmt], owner: str | None, marks: frozenset[str]
    ) -> Iterator[SuiteFunction]:
        for node in body:
            if is_function(node):
                yield SuiteFunction(node=node, owner=owner, inherited_marks=marks)

            if isinstance(node, ast.ClassDef) and node.name.startswith('Test'):
                class_marks = self.qualify_marks(
                    chain(node.decorator_list, read_pytestmark(node.body))
                )
                class_owner = join_owner(owner, node.name)
                yield from self.iter_functions_in(node.body, class_owner, marks.union(class_marks))

    def iter_test_functions(self) -> Iterator[SuiteFunction]:
        module_marks = self.qualify_marks(read_pytestmark(self.tree.body))
        yield from self.iter_functions_in(self.tree.body, None, module_marks)

    def find_names_marked(self, qualified: str) -> frozenset[str]:
        return frozenset(
            function.name
            for function in self.iter_test_functions()
            if qualified in function.inherited_marks
            or self.find_decorator(function.node, qualified)
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class CaseTableFinder:
    survey: SuiteModuleSurvey
    kept_tests: frozenset[str] = frozenset()

    def find_table_decorator(self, function: SuiteFunction) -> ast.expr | None:
        if parametrize := self.survey.find_decorator(function.node, PARAMETRIZE):
            return parametrize

        fixture = self.survey.find_decorator(function.node, FIXTURE)
        if isinstance(fixture, ast.Call) and any(
            keyword.arg == 'params' for keyword in fixture.keywords
        ):
            return fixture

        return None

    def draft_table(self, function: SuiteFunction, decorator: ast.expr) -> FindingDraft:
        import_map = self.survey.import_map
        is_fixture = import_map.qualify_decorator(decorator) == FIXTURE
        cases = 'fixture params' if is_fixture else f'{count_cases(decorator)} cases'
        return FindingDraft(
            source='suite-audit',
            path=self.survey.relative_path,
            line=function.node.lineno,
            rule=CandidateRule.PARAMETRIZE_TABLE,
            severity='warning',
            message=f'{function.name} states {cases} by hand',
            subjects=(function.name,),
        )

    def find_parametrize_tables(self) -> list[FindingDraft]:
        return [
            self.draft_table(function, decorator)
            for function in self.survey.iter_test_functions()
            if function.name not in self.kept_tests
            and (decorator := self.find_table_decorator(function))
        ]


@dataclass(slots=True, kw_only=True, frozen=True)
class ExampleClusterFinder:
    survey: SuiteModuleSurvey
    kept_tests: frozenset[str] = frozenset()
    options: SuiteOptions = field(default_factory=SuiteOptions)

    def iter_example_tests(self) -> Iterator[SuiteFunction]:
        yield from (
            function
            for function in self.survey.iter_test_functions()
            if function.node.name.startswith('test')
            and function.name not in self.kept_tests
            and not self.survey.find_decorator(function.node, GIVEN)
        )

    def iter_literal_examples(self) -> Iterator[LiteralExample]:
        for function in self.iter_example_tests():
            assertions = filter(is_assertion, ast.walk(function.node))
            yield from (
                LiteralExample(
                    callee=ast.unparse(call.func),
                    test_name=function.name,
                    line=call.lineno,
                )
                for assertion in assertions
                if (call := find_literal_call(assertion))
            )

    def draft_cluster(self, examples: list[LiteralExample]) -> FindingDraft:
        [first, *_] = examples
        test_names = tuple(dict.fromkeys(example.test_name for example in examples))
        return FindingDraft(
            source='suite-audit',
            path=self.survey.relative_path,
            line=first.line,
            rule=CandidateRule.EXAMPLE_CLUSTER,
            severity='warning',
            message=(
                f'{len(examples)} literal examples of {first.callee} across '
                f'{len(test_names)} test(s)'
            ),
            matched=first.callee,
            subjects=test_names,
        )

    def find_example_clusters(self) -> list[FindingDraft]:
        examples_by_callee: defaultdict[str, list[LiteralExample]] = defaultdict(list)
        for example in self.iter_literal_examples():
            examples_by_callee[example.callee].append(example)

        return [
            self.draft_cluster(examples)
            for examples in examples_by_callee.values()
            if len(examples) >= self.options.example_cluster_size
        ]
