"""Parsed test modules: import aliases, fixture definitions and inspected functions.

A test sees the function-scoped fixtures of its own class, of its module, and of every
conftest.py between its module and the repository root.
"""

import ast
from dataclasses import dataclass, field
from itertools import chain
from pathlib import PurePath
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

type FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(slots=True, kw_only=True, frozen=True)
class ImportMap:
    aliases: dict[str, str]

    @classmethod
    def read(cls, tree: ast.Module) -> Self:
        aliases: dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                aliases |= {alias.asname or alias.name: alias.name for alias in node.names}
            if isinstance(node, ast.ImportFrom) and node.module is not None:
                aliases |= {
                    alias.asname or alias.name: f'{node.module}.{alias.name}'
                    for alias in node.names
                }
        return cls(aliases=aliases)

    def qualify(self, node: ast.expr) -> str | None:
        if isinstance(node, ast.Name):
            return self.aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute) and (owner := self.qualify(node.value)) is not None:
            return f'{owner}.{node.attr}'
        return None

    def qualify_root(self, node: ast.expr) -> str | None:
        if isinstance(node, ast.Call):
            return self.qualify_root(node.func)
        if (name := self.qualify(node)) is not None:
            return name
        if isinstance(node, ast.Attribute | ast.Subscript):
            return self.qualify_root(node.value)
        return None

    def qualify_decorator(self, decorator: ast.expr) -> str | None:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        return self.qualify(target)

    def decorator_names(self, node: FunctionNode | ast.ClassDef) -> frozenset[str]:
        names = map(self.qualify_decorator, node.decorator_list)
        return frozenset(name for name in names if name is not None)


@dataclass(slots=True, kw_only=True, frozen=True)
class ModuleFunction:
    node: FunctionNode
    owner: ast.ClassDef | None

    @property
    def owner_name(self) -> str | None:
        if self.owner:
            return self.owner.name
        return None

    @property
    def parameter_names(self) -> tuple[str, ...]:
        arguments = self.node.args
        every = list(chain(arguments.posonlyargs, arguments.args, arguments.kwonlyargs))
        return tuple(argument.arg for argument in every if argument.arg not in {'self', 'cls'})

    def decorators(self, imports: ImportMap) -> frozenset[str]:
        owner_names = imports.decorator_names(self.owner) if self.owner else frozenset[str]()
        return imports.decorator_names(self.node) | owner_names


def iter_module_functions(tree: ast.Module) -> Iterator[ModuleFunction]:
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield ModuleFunction(node=node, owner=None)
        if isinstance(node, ast.ClassDef):
            yield from (
                ModuleFunction(node=member, owner=node)
                for member in node.body
                if isinstance(member, ast.FunctionDef | ast.AsyncFunctionDef)
            )


def keyword_text(call: ast.Call, name: str) -> str | None:
    value = next((item.value for item in call.keywords if item.arg == name), None)
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    return None


@dataclass(slots=True, kw_only=True, frozen=True)
class FixtureDefinition:
    name: str
    scope: str
    owner_name: str | None

    @classmethod
    def read(cls, function: ModuleFunction, imports: ImportMap) -> Self | None:
        decorator = next(
            (
                item
                for item in function.node.decorator_list
                if imports.qualify_decorator(item) == 'pytest.fixture'
            ),
            None,
        )
        if decorator is None:
            return None
        if not isinstance(decorator, ast.Call):
            return cls(name=function.node.name, scope='function', owner_name=function.owner_name)
        return cls(
            name=keyword_text(decorator, 'name') or function.node.name,
            scope=keyword_text(decorator, 'scope') or 'function',
            owner_name=function.owner_name,
        )

    @property
    def is_function_scoped(self) -> bool:
        return self.scope == 'function'


def read_fixtures(
    functions: Iterable[ModuleFunction], imports: ImportMap
) -> tuple[FixtureDefinition, ...]:
    found = (FixtureDefinition.read(function, imports) for function in functions)
    return tuple(fixture for fixture in found if fixture)


@dataclass(slots=True, kw_only=True, frozen=True)
class ParsedModule:
    relative: PurePath
    tree: ast.Module
    imports: ImportMap
    fixtures: tuple[FixtureDefinition, ...]
    inherited_fixtures: frozenset[str] = frozenset()

    @classmethod
    def parse(
        cls,
        source: str,
        relative: PurePath,
        inherited_fixtures: frozenset[str] = frozenset(),
    ) -> Self | None:
        try:
            tree = ast.parse(source, filename=str(relative))
        except SyntaxError:
            return None
        imports = ImportMap.read(tree)
        return cls(
            relative=relative,
            tree=tree,
            imports=imports,
            fixtures=read_fixtures(iter_module_functions(tree), imports),
            inherited_fixtures=inherited_fixtures,
        )

    @property
    def is_test_module(self) -> bool:
        return self.relative.name.startswith('test_') or self.relative.stem.endswith('_test')

    @property
    def is_root_conftest(self) -> bool:
        return self.relative == PurePath('conftest.py')

    @property
    def module_level_function_fixtures(self) -> frozenset[str]:
        return frozenset(
            fixture.name
            for fixture in self.fixtures
            if fixture.is_function_scoped and fixture.owner_name is None
        )

    def iter_functions(self) -> Iterator[ModuleFunction]:
        return iter_module_functions(self.tree)

    def visible_function_fixtures(self, function: ModuleFunction) -> frozenset[str]:
        own_class = frozenset(
            fixture.name
            for fixture in self.fixtures
            if fixture.is_function_scoped
            and fixture.owner_name is not None
            and fixture.owner_name == function.owner_name
        )
        return self.inherited_fixtures | self.module_level_function_fixtures | own_class


def read_conftest_fixtures(conftest: Path) -> frozenset[str]:
    if not conftest.is_file():
        return frozenset()
    module = ParsedModule.parse(conftest.read_text(encoding='utf-8'), conftest)
    if module:
        return module.module_level_function_fixtures
    return frozenset()


@dataclass(slots=True, kw_only=True, frozen=True)
class SourceLoader:
    root: Path
    conftest_fixtures: dict[Path, frozenset[str]] = field(default_factory=dict)

    def load(self, path: Path) -> ParsedModule | None:
        inherited = frozenset().union(*map(self.read_conftest, path.parents))
        return ParsedModule.parse(
            path.read_text(encoding='utf-8'), path.relative_to(self.root), inherited
        )

    def read_conftest(self, folder: Path) -> frozenset[str]:
        if not folder.is_relative_to(self.root):
            return frozenset()
        if folder not in self.conftest_fixtures:
            conftest = folder.joinpath('conftest.py')
            self.conftest_fixtures[folder] = read_conftest_fixtures(conftest)
        return self.conftest_fixtures[folder]
