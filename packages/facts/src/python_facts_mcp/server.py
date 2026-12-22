"""The python-facts-mcp server: three read-only tools over the project at CLAUDE_PROJECT_DIR."""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from mcp.server import mcpserver
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import Resolve
from mcp.types import ToolAnnotations
from python_agent_tools_core.exception import PythonAgentToolsError
from python_agent_tools_core.project import PROJECT_ROOT_VARIABLE

from python_facts_mcp import arguments
from python_facts_mcp.calls.mapping import CallsRequest, map_indexed_calls, render_calls_report
from python_facts_mcp.citations.checking import CitationChecker
from python_facts_mcp.diagnostics import describe_workspace
from python_facts_mcp.facts.collecting import FactsRequest, collect_facts, render_facts_document
from python_facts_mcp.imports import load_import_graph, load_project_index
from python_facts_mcp.project_root import ProjectRoot
from python_facts_mcp.result_size import OutputOptions

if TYPE_CHECKING:
    from collections.abc import Iterable
    from types import TracebackType

    from python_facts_mcp.citations.domain import CitationReport

SERVER_NAME = 'python-facts-mcp'
SERVER_INSTRUCTIONS = (
    'Facts about the Python project at CLAUDE_PROJECT_DIR. collect_python_facts,'
    ' map_python_calls and check_citations each return one JSON document. Their paths are'
    ' relative to that root and cannot leave it.'
)
READ_ONLY_LOCAL = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)
INLINE_DOCUMENT_NAME = '<text>'


class ProjectRootUnsetError(PythonAgentToolsError):
    def __init__(self) -> None:
        super().__init__(f'{PROJECT_ROOT_VARIABLE} is not set, so there is no project to read')


class ProjectRootRelativeError(PythonAgentToolsError):
    def __init__(self, *, declared: str) -> None:
        self.declared = declared
        super().__init__(f'{PROJECT_ROOT_VARIABLE} must be an absolute path, not {declared!r}')


class ProjectRootMissingError(PythonAgentToolsError):
    def __init__(self, *, declared: str) -> None:
        self.declared = declared
        super().__init__(f'{PROJECT_ROOT_VARIABLE} {declared!r} is not a directory')


class TargetPathMissingError(PythonAgentToolsError):
    def __init__(self, *, path: str) -> None:
        self.path = path
        super().__init__(f'{path} does not exist in the project')


class DocumentChoiceError(PythonAgentToolsError):
    def __init__(self) -> None:
        super().__init__('give exactly one of path and text')


type ProjectRootProblem = ProjectRootUnsetError | ProjectRootRelativeError | ProjectRootMissingError


@dataclass(slots=True, kw_only=True, frozen=True)
class DeclaredProject:
    declared: str

    @property
    def path(self) -> Path:
        return Path(self.declared)

    def get_root_problem(self) -> ProjectRootProblem | None:
        if not self.declared:
            return ProjectRootUnsetError()

        if not self.path.is_absolute():
            return ProjectRootRelativeError(declared=self.declared)

        if not self.path.is_dir():
            return ProjectRootMissingError(declared=self.declared)

        return None

    def open_root(self) -> ProjectRoot:
        if problem := self.get_root_problem():
            raise problem

        return ProjectRoot(path=self.path)


def resolve_declared_project() -> DeclaredProject:
    return DeclaredProject(declared=os.environ.get(PROJECT_ROOT_VARIABLE, ''))


ProjectDep = Annotated[DeclaredProject, Resolve(resolve_declared_project)]


@dataclass(slots=True, kw_only=True, frozen=True)
class ToolErrorTranslator:
    def __enter__(self) -> None:
        return None

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if isinstance(exc, PythonAgentToolsError):
            raise ToolError(str(exc)) from exc


def find_missing_target(root: ProjectRoot, paths: Iterable[str]) -> TargetPathMissingError | None:
    missing = next((path for path in paths if not root.resolve(path).exists()), None)
    if missing is None:
        return None

    return TargetPathMissingError(path=missing)


def check_document_or_text(root: ProjectRoot, path: str, text: str) -> CitationReport:
    if bool(path) == bool(text):
        raise DocumentChoiceError

    checker = CitationChecker(root=root)
    if path:
        return checker.check_document(path)

    return checker.check_text(text, INLINE_DOCUMENT_NAME)


def create_server() -> mcpserver.MCPServer:
    return mcpserver.MCPServer(SERVER_NAME, instructions=SERVER_INSTRUCTIONS)


server = create_server()


@server.tool(title='Collect Python facts', annotations=READ_ONLY_LOCAL, structured_output=False)
def collect_python_facts(  # noqa: PLR0913 - MCP builds the tool's arguments from these keyword parameters
    *,
    paths: arguments.ProjectPaths,
    with_function_shapes: arguments.FunctionShapes = False,
    detail: arguments.DetailLevel = arguments.DEFAULT_DETAIL,
    budget: arguments.Budget = arguments.DEFAULT_OUTPUT_BUDGET,
    project: ProjectDep,
) -> str:
    """Collect mechanical AST facts for Python modules of the project, as JSON.

    Each module lists its facts by line and kind, with a count per kind; files that
    cannot be read or parsed are listed under unparsable. The default response is a
    budgeted summary; request detail=full for facts from the requested paths. Facts
    are observations, never verdicts.
    """
    with ToolErrorTranslator():
        root = project.open_root()
        if problem := find_missing_target(root, paths):
            raise problem

        request = FactsRequest(paths=paths, with_function_shapes=with_function_shapes)
        index = load_project_index(root)
        workspace = describe_workspace(root, index.graph)
        options = OutputOptions(detail=detail, budget=budget, workspace=workspace)
        report = collect_facts(root, request, index.sources)
        return render_facts_document(report, request, options)


@server.tool(title='Map Python calls', annotations=READ_ONLY_LOCAL, structured_output=False)
def map_python_calls(  # noqa: PLR0913 - MCP builds the tool's arguments from these keyword parameters
    *,
    paths: arguments.ProjectPaths,
    symbol: arguments.SymbolReference | None = None,
    detail: arguments.DetailLevel = arguments.DEFAULT_DETAIL,
    budget: arguments.Budget = arguments.DEFAULT_OUTPUT_BUDGET,
    project: ProjectDep,
) -> str:
    """Map where the project references the symbols of the given modules, as JSON.

    Without symbol, each module gets coupling metrics and its symbols grouped by who
    references them. With symbol, every reference of that one symbol is listed by
    path and line. The default response is a budgeted summary; request detail=full
    for references and coupling facts from the requested paths. Resolution is static,
    so dynamic use is not seen.
    """
    with ToolErrorTranslator():
        root = project.open_root()
        request = CallsRequest(paths=paths, symbol=symbol)
        index = load_project_index(root)
        workspace = describe_workspace(root, index.graph)
        options = OutputOptions(detail=detail, budget=budget, workspace=workspace)
        return render_calls_report(map_indexed_calls(root, index, request), request, options)


@server.tool(title='Check citations', annotations=READ_ONLY_LOCAL, structured_output=False)
def check_citations(
    *,
    path: arguments.DocumentPath = arguments.NOT_GIVEN,
    text: arguments.DocumentText = arguments.NOT_GIVEN,
    project: ProjectDep,
) -> str:
    """Check every path.py:line citation and its backticked quote in Markdown, as JSON.

    Give exactly one of path and text. The report lists each failing citation with
    its problem and each table row that holds no citation; passed is true when both
    lists are empty. A failed check is a report, not an error.
    """
    with ToolErrorTranslator():
        root = project.open_root()
        report = check_document_or_text(root, path, text)
        workspace = describe_workspace(root, load_import_graph(root))
        document = report.model_dump(mode='json') | {'workspace': workspace}
        return json.dumps(document, separators=(',', ':'))
