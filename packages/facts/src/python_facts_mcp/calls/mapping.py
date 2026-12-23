"""Who uses each target module and symbol, and which test files import it."""

from dataclasses import dataclass
from heapq import nsmallest
from itertools import chain
from typing import TYPE_CHECKING

from python_agent_tools_core.core.exception import PythonAgentToolsError
from python_facts_mcp.calls.projections import (
    CallMapViews,
    CallsCounts,
    CallsReport,
    CallsSummary,
    ModuleCalls,
    ModuleMetrics,
    Narrowing,
    RankedModule,
    RankedSymbol,
    ReferencesCounts,
    ReferencesSummary,
    SymbolCategoryCounts,
    SymbolDefinitionRecord,
    SymbolReferencesReport,
    SymbolSummary,
    SymbolUsageRecord,
)
from python_facts_mcp.calls.references import (
    describe_symbol_usage,
    find_symbol_usages,
    index_references,
    map_parents,
)
from python_facts_mcp.calls.symbols import list_left_out, list_left_out_definers, select_targets
from python_facts_mcp.imports import load_project_index
from python_facts_mcp.parsing.sources import describe_unreadable, display_path
from python_facts_mcp.parsing.syntax import FUNCTION_TYPES, count_parameters, count_statements
from python_facts_mcp.result_size import SummaryLimits, render_sized_document

if TYPE_CHECKING:
    from collections.abc import Iterable

    from python_agent_tools_core.services.project_root import ProjectRoot
    from python_facts_mcp.calls.domain import ModuleScope, SymbolUsage, TargetedProject
    from python_facts_mcp.calls.references import ReferenceIndex
    from python_facts_mcp.imports import ImportGraph, ProjectIndex
    from python_facts_mcp.parsing.sources import UnparsableSource
    from python_facts_mcp.result_size import OutputOptions

type ExternalSymbol = tuple[str, SymbolSummary]


class UnknownTargetPathsError(PythonAgentToolsError):
    def __init__(self, *, paths: frozenset[str]) -> None:
        self.paths = paths
        super().__init__(f'not discovered project modules: {", ".join(sorted(paths))}')


@dataclass(slots=True, kw_only=True, frozen=True)
class CallsRequest:
    paths: tuple[str, ...]
    symbol: str | None = None


def resolve_target_paths(root: ProjectRoot, paths: Iterable[str]) -> frozenset[str]:
    found = chain.from_iterable(map(root.python_files, paths))
    return frozenset(display_path(root, path) for path in found)


def get_targets_problem(
    root: ProjectRoot, index: ProjectIndex, paths: Iterable[str]
) -> UnknownTargetPathsError | None:
    requested = tuple(paths)
    missing = frozenset(path for path in requested if not root.resolve(path).exists())
    parsed = frozenset(module.source.path for module in index.sources.modules)
    unreadable = frozenset(item.path for item in index.sources.unreadable)
    unknown = missing | (resolve_target_paths(root, requested) - parsed - unreadable)
    if not unknown:
        return None

    return UnknownTargetPathsError(paths=unknown)


def record_usage(usage: SymbolUsage) -> SymbolUsageRecord:
    definition = SymbolDefinitionRecord.model_validate(usage.definition, from_attributes=True)
    return SymbolUsageRecord(definition=definition, references=usage.references)


def summarize_usage(record: SymbolUsageRecord) -> SymbolSummary:
    definition = record.definition
    return SymbolSummary(
        name=definition.name,
        kind=definition.kind,
        line=definition.line,
        referencing_paths=record.referencing_paths,
        context_counts=record.context_counts,
    )


def find_test_importers(graph: ImportGraph, module: str) -> tuple[str, ...]:
    importers = (graph.modules[name] for name in graph.dependents_of(module))
    return tuple(sorted(ref.path for ref in importers if ref.is_test))


def measure_module(scope: ModuleScope, graph: ImportGraph) -> ModuleMetrics:
    placed = map_parents(scope.module.tree).items()
    functions = tuple((node, parent) for node, parent in placed if isinstance(node, FUNCTION_TYPES))
    statements = (count_statements(function) for function, _ in functions)
    parameters = (count_parameters(function, parent).parameters for function, parent in functions)
    private = sum(item.name.startswith('_') for item in scope.symbols)
    return ModuleMetrics(
        path=scope.path,
        module=scope.name,
        fan_in=len(graph.dependents_of(scope.name)),
        fan_out=len(graph.dependencies_of(scope.name)),
        public_symbols=len(scope.symbols) - private,
        private_symbols=private,
        function_count=len(functions),
        max_function_statements=max(statements, default=0),
        max_parameters=max(parameters, default=0),
        test_paths=find_test_importers(graph, scope.name),
    )


def summarize_module(
    scope: ModuleScope, references: ReferenceIndex, graph: ImportGraph
) -> ModuleCalls:
    records = tuple(map(record_usage, describe_symbol_usage(scope.symbols, references)))
    external = (item for item in records if item.referencing_paths)
    internal = (item for item in records if item.references and not item.referencing_paths)
    unreferenced = (item for item in records if not item.references)
    return ModuleCalls(
        metrics=measure_module(scope, graph),
        external=tuple(map(summarize_usage, external)),
        internal_only=tuple(item.definition.name for item in internal),
        unreferenced=tuple(item.definition.name for item in unreferenced),
    )


def map_modules(
    project: TargetedProject, graph: ImportGraph, unparsable: tuple[UnparsableSource, ...]
) -> CallsReport:
    references = index_references(project.definitions, project.scopes.values())
    modules = (summarize_module(scope, references, graph) for scope in project.targets)
    left_out = list_left_out(graph)
    return CallsReport(modules=tuple(modules), unparsable=unparsable, left_out=left_out)


def map_calls(root: ProjectRoot, request: CallsRequest) -> CallsReport | SymbolReferencesReport:
    return map_indexed_calls(root, load_project_index(root), request)


def map_indexed_calls(
    root: ProjectRoot, index: ProjectIndex, request: CallsRequest
) -> CallsReport | SymbolReferencesReport:
    if problem := get_targets_problem(root, index, request.paths):
        raise problem

    project = select_targets(index, resolve_target_paths(root, request.paths))
    unparsable = tuple(map(describe_unreadable, project.unreadable))
    if request.symbol is None:
        return map_modules(project, index.graph, unparsable)

    usages = find_symbol_usages(project, request.symbol)
    return SymbolReferencesReport(
        name=request.symbol,
        symbols=tuple(map(record_usage, usages)),
        unparsable=unparsable,
        left_out=list_left_out(index.graph),
        defined_in_left_out=list_left_out_definers(index, request.symbol),
    )


def count_calls(report: CallsReport) -> CallsCounts:
    modules = report.modules
    return CallsCounts(
        modules=len(modules),
        symbol_categories=SymbolCategoryCounts(
            external=sum(len(module.external) for module in modules),
            internal_only=sum(len(module.internal_only) for module in modules),
            unreferenced=sum(len(module.unreferenced) for module in modules),
        ),
        unparsable=len(report.unparsable),
        left_out=len(report.left_out),
    )


def count_references(report: SymbolReferencesReport) -> ReferencesCounts:
    return ReferencesCounts(
        symbols=len(report.symbols),
        references=sum(symbol.reference_count for symbol in report.symbols),
        unparsable=len(report.unparsable),
        left_out=len(report.left_out),
        defined_in_left_out=len(report.defined_in_left_out),
    )


def rank_module(module: ModuleCalls) -> tuple[int, int, str]:
    metrics = module.metrics
    coupling = metrics.fan_in + metrics.fan_out
    return (-coupling, -metrics.max_function_statements, metrics.path)


def rank_external_symbol(item: ExternalSymbol) -> tuple[int, str, str]:
    path, symbol = item
    return (-sum(symbol.context_counts.values()), path, symbol.name)


def rank_symbol_usage(record: SymbolUsageRecord) -> tuple[int, str, str]:
    definition = record.definition
    return (-record.reference_count, definition.path, definition.name)


def present_module(module: ModuleCalls) -> RankedModule:
    return RankedModule.model_validate(module.metrics, from_attributes=True)


def present_external_symbol(item: ExternalSymbol) -> RankedSymbol:
    path, symbol = item
    references = sum(symbol.context_counts.values())
    return RankedSymbol(path=path, name=symbol.name, kind=symbol.kind, references=references)


def present_symbol_usage(record: SymbolUsageRecord) -> RankedSymbol:
    definition = record.definition
    return RankedSymbol(
        path=definition.path,
        name=definition.name,
        kind=definition.kind,
        references=record.reference_count,
    )


def view_calls_report(
    report: CallsReport, narrowing: Narrowing, limits: SummaryLimits | None = None
) -> CallMapViews:
    limits = limits or SummaryLimits()
    counts = count_calls(report)
    external = tuple(
        (module.metrics.path, symbol) for module in report.modules for symbol in module.external
    )
    modules = nsmallest(limits.modules, report.modules, key=rank_module)
    symbols = nsmallest(limits.symbols, external, key=rank_external_symbol)
    summary = CallsSummary(
        counts=counts,
        modules=tuple(map(present_module, modules)),
        top_referenced_symbols=tuple(map(present_external_symbol, symbols)),
        narrowing=narrowing,
        left_out=report.left_out[: limits.left_out],
    )
    truncated = (
        len(report.modules) > limits.modules
        or len(external) > limits.symbols
        or len(report.left_out) > limits.left_out
    )
    return CallMapViews(report=report, summary=summary, counts=counts, truncated=truncated)


def view_references_report(
    report: SymbolReferencesReport, narrowing: Narrowing, limits: SummaryLimits | None = None
) -> CallMapViews:
    limits = limits or SummaryLimits()
    counts = count_references(report)
    symbols = nsmallest(limits.symbols, report.symbols, key=rank_symbol_usage)
    summary = ReferencesSummary(
        counts=counts,
        top_referenced_symbols=tuple(map(present_symbol_usage, symbols)),
        narrowing=narrowing,
        left_out=report.left_out[: limits.left_out],
        defined_in_left_out=report.defined_in_left_out[: limits.left_out],
    )
    truncated = (
        len(report.symbols) > limits.symbols
        or len(report.left_out) > limits.left_out
        or len(report.defined_in_left_out) > limits.left_out
    )
    return CallMapViews(report=report, summary=summary, counts=counts, truncated=truncated)


def render_calls_document(root: ProjectRoot, request: CallsRequest, options: OutputOptions) -> str:
    return render_calls_report(map_calls(root, request), request, options)


def render_calls_report(
    report: CallsReport | SymbolReferencesReport, request: CallsRequest, options: OutputOptions
) -> str:
    narrowing = Narrowing(paths=request.paths, symbol=request.symbol)
    if isinstance(report, CallsReport):
        return render_sized_document(view_calls_report(report, narrowing), options)

    return render_sized_document(view_references_report(report, narrowing), options)
