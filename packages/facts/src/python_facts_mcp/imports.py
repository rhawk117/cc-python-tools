"""The graph of imports between project modules, built from sources without running them."""

import ast
from dataclasses import dataclass
from itertools import chain
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING

from python_facts_mcp.parsing.sources import load_sources, stream_modules

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping
    from pathlib import Path

    from python_agent_tools_core.services.project_root import ProjectRoot

    from python_facts_mcp.parsing.sources import LoadedSources, ParsedModule

TEST_DIRECTORY_NAMES = frozenset({'tests', 'test'})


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


def member_source_root(member: Path) -> Path:
    source_folder = member.joinpath('src')
    if source_folder.is_dir():
        return source_folder
    return member


def count_parts(path: Path) -> int:
    return len(path.parts)


@dataclass(slots=True, kw_only=True, frozen=True)
class SourceLayout:
    project_root: ProjectRoot

    def list_source_roots(self, file_path: Path) -> tuple[Path, ...]:
        root = self.project_root.resolved
        folders = (folder for folder in file_path.parents if folder.is_relative_to(root))
        members = (folder for folder in folders if folder.joinpath('pyproject.toml').is_file())
        return tuple(map(member_source_root, members))

    def list_member_source_roots(self) -> tuple[Path, ...]:
        members = (path.parent for path in self.project_root.collect_pyproject_paths())
        return tuple(map(member_source_root, members))

    def list_project_source_roots(self) -> tuple[Path, ...]:
        roots = (*self.list_member_source_roots(), self.project_root.resolved)
        return tuple(dict.fromkeys(roots))

    def name_module(self, path: str) -> str:
        absolute = self.project_root.resolve(path)
        bases = (*self.list_source_roots(absolute), self.project_root.resolved)
        containing = (base for base in bases if absolute.is_relative_to(base))
        deepest = max(containing, key=count_parts)
        parts = absolute.relative_to(deepest).with_suffix('').parts
        return '.'.join(part for part in parts if part != '__init__')


def is_test_path(path: str) -> bool:
    location = PurePosixPath(path)
    if not TEST_DIRECTORY_NAMES.isdisjoint(location.parent.parts):
        return True
    return location.name.startswith('test_') or location.name.endswith('_test.py')


def longest_module_prefix(dotted_name: str, modules: Mapping[str, ModuleRef]) -> str | None:
    parts = dotted_name.split('.')
    prefixes = ('.'.join(parts[:size]) for size in range(len(parts), 0, -1))
    return next((name for name in prefixes if name and name in modules), None)


def absolute_from_module(importer: ModuleRef, node: ast.ImportFrom) -> str:
    if node.level == 0:
        return node.module or ''
    package = importer.package_parts
    if node.level > max(1, len(package)):
        return '.' * node.level + (node.module or '')
    kept = len(package) - node.level + 1
    tail = (node.module,) if node.module else ()
    return '.'.join((*package[:kept], *tail))


def bindings_from_import(importer: ModuleRef, node: ast.Import) -> Iterator[ImportBinding]:
    for alias in node.names:
        local_name = alias.asname or alias.name.partition('.')[0]
        bound_name = alias.name if alias.asname else local_name
        yield ImportBinding(
            importer=importer.name,
            local_name=local_name,
            bound_name=bound_name,
            requested_name=alias.name,
            line=node.lineno,
        )


def bindings_from_import_from(importer: ModuleRef, node: ast.ImportFrom) -> Iterator[ImportBinding]:
    origin = absolute_from_module(importer, node)
    for alias in node.names:
        imported = '' if alias.name == '*' else alias.name
        qualified = '.'.join(filter(None, (origin, imported)))
        yield ImportBinding(
            importer=importer.name,
            local_name=alias.asname or alias.name,
            bound_name=qualified,
            requested_name=qualified,
            line=node.lineno,
        )


def collect_bindings(importer: ModuleRef, tree: ast.Module) -> Iterator[ImportBinding]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from bindings_from_import(importer, node)

        if isinstance(node, ast.ImportFrom):
            yield from bindings_from_import_from(importer, node)


def edge_for(binding: ImportBinding, modules: Mapping[str, ModuleRef]) -> ImportEdge | None:
    target = longest_module_prefix(binding.requested_name, modules)
    if target is None or target == binding.importer:
        return None
    return ImportEdge(importer=binding.importer, imported=target, line=binding.line)


def edges_from_bindings(
    bindings: Iterable[ImportBinding], modules: Mapping[str, ModuleRef]
) -> tuple[ImportEdge, ...]:
    candidates = (edge_for(binding, modules) for binding in bindings)
    first_by_pair: dict[tuple[str, str], ImportEdge] = {}
    for edge in filter(None, candidates):
        first_by_pair.setdefault((edge.importer, edge.imported), edge)

    return tuple(first_by_pair.values())


@dataclass(slots=True, kw_only=True, frozen=True)
class ModuleImports:
    ref: ModuleRef
    bindings: tuple[ImportBinding, ...]


def read_module_imports(layout: SourceLayout, module: ParsedModule) -> ModuleImports:
    ref = ModuleRef(
        name=layout.name_module(module.source.path),
        path=module.source.path,
        is_test=is_test_path(module.source.path),
    )
    return ModuleImports(ref=ref, bindings=tuple(collect_bindings(ref, module.tree)))


def build_import_graph(project_root: ProjectRoot, modules: Iterable[ParsedModule]) -> ImportGraph:
    layout = SourceLayout(project_root=project_root)
    imports = tuple(read_module_imports(layout, module) for module in modules)
    refs = tuple(item.ref for item in imports)
    by_name = MappingProxyType({ref.name: ref for ref in refs})
    bindings = tuple(chain.from_iterable(item.bindings for item in imports))
    return ImportGraph(
        modules=by_name,
        bindings=bindings,
        edges=edges_from_bindings(bindings, by_name),
        left_out=tuple(ref for ref in refs if by_name[ref.name] is not ref),
    )


def load_import_graph(project_root: ProjectRoot) -> ImportGraph:
    return build_import_graph(project_root, stream_modules(project_root))


def load_project_index(project_root: ProjectRoot) -> ProjectIndex:
    sources = load_sources(project_root, ('.',))
    return ProjectIndex(sources=sources, graph=build_import_graph(project_root, sources.modules))


def find_package_directory(
    project_root: ProjectRoot, name: str, source_roots: Iterable[Path]
) -> Path | None:
    resolved = (source_root.joinpath(name).resolve() for source_root in source_roots)
    return next(
        (path for path in resolved if path.is_dir() and path.is_relative_to(project_root.resolved)),
        None,
    )


def unindexed_packages_for(
    project_root: ProjectRoot, graph: ImportGraph
) -> tuple[UnindexedPackage, ...]:
    source_roots = SourceLayout(project_root=project_root).list_project_source_roots()
    found = (
        (name, find_package_directory(project_root, name, source_roots))
        for name in sorted(graph.external_packages)
    )
    return tuple(
        UnindexedPackage(
            name=name, directory=directory.relative_to(project_root.resolved).as_posix()
        )
        for name, directory in found
        if directory is not None
    )
