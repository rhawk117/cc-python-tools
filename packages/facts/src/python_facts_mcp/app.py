"""The python-facts-mcp server: three read-only tools over the project at CLAUDE_PROJECT_DIR."""

import json

from mcp.server import mcpserver
from mcp.types import ToolAnnotations

from python_facts_mcp import resolve
from python_facts_mcp.schemas import arguments
from python_facts_mcp.schemas.result_size import OutputOptions
from python_facts_mcp.services.calls.mapping import (
    CallsRequest,
    map_indexed_calls,
    render_calls_report,
)
from python_facts_mcp.services.citations.checking import (
    check_document_or_text,
    get_document_choice_problem,
)
from python_facts_mcp.services.diagnostics import describe_workspace
from python_facts_mcp.services.facts.collecting import (
    FactsRequest,
    collect_facts,
    render_facts_document,
)
from python_facts_mcp.services.imports import load_import_graph, load_project_index

SERVER_NAME = 'python-facts-mcp'
SERVER_INSTRUCTIONS = (
    'Facts about the Python project at CLAUDE_PROJECT_DIR. collect_python_facts,'
    ' map_python_calls and check_citations each return one JSON document. Their paths are'
    ' relative to that root and cannot leave it.'
)
READ_ONLY_LOCAL = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)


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
    call_stack: resolve.ToolCallStackDep,
) -> str:
    """Collect mechanical AST facts for Python modules of the project, as JSON.

    Each module lists its facts by line and kind, with a count per kind; files that
    cannot be read or parsed are listed under unparsable. The default response is a
    budgeted summary; request detail=full for facts from the requested paths. Facts
    are observations, never verdicts.
    """
    with call_stack.create_callstack():
        root = call_stack.project.open_root()
        if problem := resolve.find_missing_target(root, paths):
            raise problem

        request = FactsRequest(paths=paths, with_function_shapes=with_function_shapes)
        index = load_project_index(root)
        workspace = describe_workspace(root, index.graph).model_dump(mode='json')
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
    call_stack: resolve.ToolCallStackDep,
) -> str:
    """Map where the project references the symbols of the given modules, as JSON.

    Without symbol, each module gets coupling metrics and its symbols grouped by who
    references them. With symbol, every reference of that one symbol is listed by
    path and line. The default response is a budgeted summary; request detail=full
    for references and coupling facts from the requested paths. Resolution is static,
    so dynamic use is not seen. A result can carry left_out: modules left out because
    another module has the same name, each with the module kept. With symbol, it can
    also carry defined_in_left_out: the left out paths that define that symbol.
    """
    with call_stack.create_callstack():
        root = call_stack.project.open_root()
        request = CallsRequest(paths=paths, symbol=symbol)
        index = load_project_index(root)
        workspace = describe_workspace(root, index.graph).model_dump(mode='json')
        options = OutputOptions(detail=detail, budget=budget, workspace=workspace)
        return render_calls_report(map_indexed_calls(root, index, request), request, options)


@server.tool(title='Check citations', annotations=READ_ONLY_LOCAL, structured_output=False)
def check_citations(
    *,
    path: arguments.DocumentPath = arguments.NOT_GIVEN,
    text: arguments.DocumentText = arguments.NOT_GIVEN,
    call_stack: resolve.ToolCallStackDep,
) -> str:
    """Check every path.py:line citation and its backticked quote in Markdown, as JSON.

    Give exactly one of path and text. The report lists each failing citation with
    its problem and each table row that holds no citation; passed is true when both
    lists are empty. A failed check is a report, not an error.
    """
    with call_stack.create_callstack():
        root = call_stack.project.open_root()
        if problem := get_document_choice_problem(path, text):
            raise problem

        report = check_document_or_text(root, path, text)
        workspace = describe_workspace(root, load_import_graph(root)).model_dump(mode='json')
        document = report.model_dump(mode='json') | {'workspace': workspace}
        return json.dumps(document, separators=(',', ':'))
