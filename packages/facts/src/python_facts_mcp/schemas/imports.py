"""The records of the graph of imports between project modules."""

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from python_facts_mcp.schemas.sources import LoadedSources


@dataclass(slots=True, kw_only=True, frozen=True)
class ModuleRef:
    name: str
    path: str
    is_test: bool

    @property
    def is_package(self) -> bool:
        return PurePosixPath(self.path).name == '__init__.py'

    @property
    def package_parts(self) -> tuple[str, ...]:
        parts = tuple(self.name.split('.')) if self.name else ()
        if self.is_package:
            return parts
        return parts[:-1]


@dataclass(slots=True, kw_only=True, frozen=True)
class ImportBinding:
    importer: str
    local_name: str
    bound_name: str
    requested_name: str
    line: int

    @property
    def is_star(self) -> bool:
        return self.local_name == '*'


@dataclass(slots=True, kw_only=True, frozen=True)
class ImportEdge:
    importer: str
    imported: str
    line: int


@dataclass(slots=True, kw_only=True, frozen=True)
class ImportGraph:
    modules: Mapping[str, ModuleRef]
    bindings: tuple[ImportBinding, ...]
    edges: tuple[ImportEdge, ...]
    left_out: tuple[ModuleRef, ...]

    @property
    def internal_packages(self) -> frozenset[str]:
        return frozenset(name.partition('.')[0] for name in self.modules)

    @property
    def external_packages(self) -> frozenset[str]:
        requested = (item.requested_name.partition('.')[0] for item in self.bindings)
        internal = self.internal_packages
        return frozenset(name for name in requested if name and name not in internal)

    def dependencies_of(self, module: str) -> tuple[str, ...]:
        targets = {edge.imported for edge in self.edges if edge.importer == module}
        return tuple(sorted(targets))

    def dependents_of(self, module: str) -> tuple[str, ...]:
        importers = {edge.importer for edge in self.edges if edge.imported == module}
        return tuple(sorted(importers))

    def bindings_in(self, module: str) -> tuple[ImportBinding, ...]:
        return tuple(item for item in self.bindings if item.importer == module)


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectIndex:
    sources: LoadedSources
    graph: ImportGraph


@dataclass(slots=True, kw_only=True, frozen=True)
class UnindexedPackage:
    name: str
    directory: str
