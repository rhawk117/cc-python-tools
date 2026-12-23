"""The `call` matcher: a call to a named callee or method, narrowed by conditions on its
keywords, its first argument and the decorators of the function around it."""

import ast
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from test_harness.schemas.base import FrozenStruct
from test_harness.services.idioms.matchers.base import Match

if TYPE_CHECKING:
    from collections.abc import Iterator

    from test_harness.services.idioms.source import ImportMap, ParsedModule


@dataclass(slots=True, kw_only=True, frozen=True)
class CallSite:
    call: ast.Call
    imports: ImportMap
    decorators: frozenset[str]

    @property
    def keyword_names(self) -> frozenset[str]:
        return frozenset(item.arg for item in self.call.keywords if item.arg is not None)

    @property
    def first_argument(self) -> ast.expr | None:
        return next(iter(self.call.args), None)

    @property
    def first_text(self) -> str | None:
        argument = self.first_argument
        if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
            return argument.value
        return None

    @property
    def first_argument_is_set(self) -> bool:
        argument = self.first_argument
        if isinstance(argument, ast.Set | ast.SetComp):
            return True
        is_call = isinstance(argument, ast.Call)
        return is_call and self.imports.qualify(argument.func) in {'set', 'frozenset'}


def iter_call_sites(
    node: ast.AST, imports: ImportMap, decorators: frozenset[str] = frozenset()
) -> Iterator[CallSite]:
    for child in ast.iter_child_nodes(node):
        is_function = isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef)
        inner = imports.decorator_names(child) if is_function else decorators
        if isinstance(child, ast.Call):
            yield CallSite(call=child, imports=imports, decorators=decorators)
        yield from iter_call_sites(child, imports, inner)


class KeywordCondition(FrozenStruct, frozen=True, tag_field='condition', tag='keywords'):
    present: frozenset[str] = frozenset()
    absent: frozenset[str] = frozenset()
    only: frozenset[str] | None = None

    def holds(self, site: CallSite) -> bool:
        names = site.keyword_names
        outside_only = self.only is None or not names <= self.only
        return names >= self.present and names.isdisjoint(self.absent) and outside_only

    def describe(self) -> str:
        return ', '.join(self.iter_facts())

    def iter_facts(self) -> Iterator[str]:
        yield from (f'with {name}=' for name in sorted(self.present))
        yield from (f'without {name}=' for name in sorted(self.absent))
        if self.only is not None:
            allowed = ', '.join(sorted(self.only))
            yield f'with a keyword other than {allowed}'


class FirstArgumentCondition(
    FrozenStruct, frozen=True, tag_field='condition', tag='first-argument'
):
    equals: str | None = None
    is_set: bool = False
    pattern: str | None = None
    pattern_absent: str | None = None

    def holds(self, site: CallSite) -> bool:
        text = site.first_text or ''
        return all((
            self.equals is None or text == self.equals,
            not self.is_set or site.first_argument_is_set,
            self.pattern is None or re.search(self.pattern, text) is not None,
            self.pattern_absent is None or re.search(self.pattern_absent, text) is None,
        ))

    def describe(self) -> str:
        return ' '.join(self.iter_facts())

    def iter_facts(self) -> Iterator[str]:
        if self.equals is not None:
            yield f'first argument {self.equals!r}'
        if self.is_set:
            yield 'first argument a set'
        if self.pattern is not None:
            yield f'first argument matching {self.pattern}'
        if self.pattern_absent is not None:
            yield f'and not {self.pattern_absent}'


class DecoratorCondition(FrozenStruct, frozen=True, tag_field='condition', tag='inside-decorator'):
    names: frozenset[str]

    def holds(self, site: CallSite) -> bool:
        return not site.decorators.isdisjoint(self.names)

    def describe(self) -> str:
        decorators = ', '.join(sorted(self.names))
        return f'inside a function decorated with {decorators}'


type CallCondition = KeywordCondition | FirstArgumentCondition | DecoratorCondition


class MethodTarget(FrozenStruct, frozen=True):
    name: str
    receiver_module: str

    def targets(self, call: ast.Call, imports: ImportMap) -> bool:
        if not isinstance(call.func, ast.Attribute) or call.func.attr != self.name:
            return False
        receiver = imports.qualify_root(call.func.value) or ''
        return receiver.startswith(self.receiver_module)

    def describe(self) -> str:
        return f'.{self.name}() on a {self.receiver_module} value'


class CallMatch(FrozenStruct, frozen=True, tag_field='matcher', tag='call'):
    callees: frozenset[str] = frozenset()
    method: MethodTarget | None = None
    bare_references: bool = False
    when: tuple[CallCondition, ...] = ()

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        sites = iter_call_sites(module.tree, module.imports)
        yield from (Match.at(site.call) for site in sites if self.matches(site))
        if self.bare_references:
            yield from map(Match.at, self.iter_bare_references(module))

    def describe(self) -> str:
        target = self.method.describe() if self.method else ', '.join(sorted(self.callees))
        conditions = [condition.describe() for condition in self.when]
        return '; '.join([f'call: {target}', *conditions])

    def matches(self, site: CallSite) -> bool:
        return self.targets(site) and all(condition.holds(site) for condition in self.when)

    def targets(self, site: CallSite) -> bool:
        if self.method:
            return self.method.targets(site.call, site.imports)
        return site.imports.qualify(site.call.func) in self.callees

    def iter_bare_references(self, module: ParsedModule) -> Iterator[ast.expr]:
        called = {id(node.func) for node in ast.walk(module.tree) if isinstance(node, ast.Call)}
        references = (
            node
            for node in ast.walk(module.tree)
            if isinstance(node, ast.Name | ast.Attribute) and id(node) not in called
        )
        yield from (node for node in references if module.imports.qualify(node) in self.callees)
