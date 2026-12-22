"""The symbols a project defines at top level and the places that use them."""

from dataclasses import dataclass
from enum import StrEnum, auto
from itertools import chain
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from python_facts_mcp.imports import ImportBinding
    from python_facts_mcp.parsing.sources import ParsedModule, UnreadableSource


class SymbolKind(StrEnum):
    FUNCTION = auto()
    CLASS = auto()
    CONSTANT = auto()


class ReferenceContext(StrEnum):
    CALL = auto()
    IMPORT = auto()
    ANNOTATION = auto()
    NAME = auto()


@dataclass(slots=True, kw_only=True, frozen=True, order=True)
class Reference:
    path: str
    line: int
    context: ReferenceContext


@dataclass(slots=True, kw_only=True, frozen=True)
class SymbolDefinition:
    module: str
    path: str
    name: str
    kind: SymbolKind
    line: int

    @property
    def qualified_name(self) -> str:
        return f'{self.module}.{self.name}'

    def matches(self, requested: str) -> bool:
        return requested in {self.name, self.qualified_name}


@dataclass(slots=True, kw_only=True, frozen=True)
class SymbolUsage:
    definition: SymbolDefinition
    references: tuple[Reference, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class ModuleScope:
    name: str
    module: ParsedModule
    bindings: tuple[ImportBinding, ...]
    symbols: tuple[SymbolDefinition, ...]

    @property
    def path(self) -> str:
        return self.module.source.path

    @property
    def local_names(self) -> Mapping[str, str]:
        imported = {item.local_name: item.bound_name for item in self.bindings if not item.is_star}
        defined = {item.name: item.qualified_name for item in self.symbols}
        return MappingProxyType(imported | defined)


@dataclass(slots=True, kw_only=True, frozen=True)
class TargetedProject:
    scopes: Mapping[str, ModuleScope]
    targets: tuple[ModuleScope, ...]
    unreadable: tuple[UnreadableSource, ...]

    @property
    def definitions(self) -> tuple[SymbolDefinition, ...]:
        return tuple(chain.from_iterable(scope.symbols for scope in self.targets))
