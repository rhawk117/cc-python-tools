"""Facts from every collector for each Python file under the requested paths."""

from dataclasses import dataclass
from itertools import chain
from operator import attrgetter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.fact_views import Narrowing
from python_facts_mcp.schemas.facts import FactsReport, ModuleFacts
from python_facts_mcp.schemas.sources import LoadedSources, ParsedModule, UnparsableSource
from python_facts_mcp.services.facts.annotations import create_annotation_detectors
from python_facts_mcp.services.facts.async_calls import create_async_call_detectors
from python_facts_mcp.services.facts.classes import create_class_detectors
from python_facts_mcp.services.facts.comments import (
    create_comment_collectors,
    create_docstring_detectors,
)
from python_facts_mcp.services.facts.control_flow import create_control_flow_detectors
from python_facts_mcp.services.facts.exceptions import create_exception_detectors
from python_facts_mcp.services.facts.functions import create_function_shape_detectors
from python_facts_mcp.services.facts.module_state import create_module_state_detectors
from python_facts_mcp.services.facts.projections import FactsViews
from python_facts_mcp.services.facts.traversal import run_detectors
from python_facts_mcp.services.parsing.sources import (
    NOTHING_LOADED,
    TOO_DEEP_MESSAGE,
    describe_unreadable,
    load_sources,
)
from python_facts_mcp.services.result_size import render_sized_document

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from python_agent_tools_core.services.project_root import ProjectRoot

    from python_facts_mcp.core.interfaces import FactCollector, NodeDetector
    from python_facts_mcp.schemas.result_size import OutputOptions
    from python_facts_mcp.schemas.sources import ParseOutcome


@dataclass(slots=True, kw_only=True, frozen=True)
class FactsRequest:
    paths: tuple[str, ...]
    with_function_shapes: bool = False


@dataclass(slots=True, kw_only=True, frozen=True)
class FactCatalog:
    node_detectors: tuple[NodeDetector, ...]
    module_collectors: tuple[FactCollector, ...]


def create_fact_catalog(request: FactsRequest) -> FactCatalog:
    shape_detectors: tuple[NodeDetector, ...] = ()
    if request.with_function_shapes:
        shape_detectors = create_function_shape_detectors()

    node_detectors = (
        *create_control_flow_detectors(),
        *create_exception_detectors(),
        *create_class_detectors(),
        *shape_detectors,
        *create_module_state_detectors(),
        *create_annotation_detectors(),
        *create_docstring_detectors(),
        *create_async_call_detectors(),
    )
    return FactCatalog(
        node_detectors=node_detectors,
        module_collectors=create_comment_collectors(),
    )


def path_of(outcome: ParseOutcome) -> str:
    if isinstance(outcome, ParsedModule):
        return outcome.source.path

    return outcome.path


def locate_outcome(outcome: ParseOutcome) -> PurePosixPath:
    return PurePosixPath(path_of(outcome))


def order_distinct_sources(
    root: ProjectRoot, outcomes: Iterable[ParseOutcome]
) -> tuple[ParseOutcome, ...]:
    distinct: dict[Path, ParseOutcome] = {}
    for outcome in outcomes:
        distinct.setdefault(root.resolved.joinpath(path_of(outcome)).resolve(), outcome)

    return tuple(sorted(distinct.values(), key=locate_outcome))


def load_distinct_sources(
    root: ProjectRoot, paths: Iterable[str], indexed: LoadedSources
) -> LoadedSources:
    loaded = load_sources(root, paths, indexed)
    distinct = order_distinct_sources(root, chain(loaded.modules, loaded.unreadable))
    modules = tuple(item for item in distinct if isinstance(item, ParsedModule))
    unreadable = tuple(item for item in distinct if not isinstance(item, ParsedModule))
    return LoadedSources(modules=modules, unreadable=unreadable)


def collect_module_facts(module: ParsedModule, catalog: FactCatalog) -> ModuleFacts:
    detected = run_detectors(module.tree, catalog.node_detectors)
    collected = (collector.collect(module) for collector in catalog.module_collectors)
    ordered = sorted(chain(detected, *collected), key=attrgetter('line', 'detail.kind'))
    return ModuleFacts(
        path=module.source.path,
        line_count=module.source.line_count,
        facts=tuple(ordered),
    )


def collect_facts_or_unparsable(
    module: ParsedModule, catalog: FactCatalog
) -> ModuleFacts | UnparsableSource:
    try:
        return collect_module_facts(module, catalog)
    except RecursionError:
        return UnparsableSource(path=module.source.path, line=None, message=TOO_DEEP_MESSAGE)


def collect_facts(
    root: ProjectRoot, request: FactsRequest, indexed: LoadedSources = NOTHING_LOADED
) -> FactsReport:
    catalog = create_fact_catalog(request)
    loaded = load_distinct_sources(root, request.paths, indexed)
    outcomes = tuple(collect_facts_or_unparsable(module, catalog) for module in loaded.modules)
    modules = tuple(item for item in outcomes if isinstance(item, ModuleFacts))
    too_deep = (item for item in outcomes if isinstance(item, UnparsableSource))
    unreadable = map(describe_unreadable, loaded.unreadable)
    return FactsReport(modules=modules, unparsable=(*unreadable, *too_deep))


def render_facts_document(
    report: FactsReport, request: FactsRequest, options: OutputOptions
) -> str:
    narrowing = Narrowing(paths=request.paths, with_function_shapes=request.with_function_shapes)
    views = FactsViews(report=report, narrowing=narrowing)
    return render_sized_document(views, options)
