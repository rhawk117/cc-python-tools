"""A client of the facts server, and the sample shop project its end-to-end tests read."""

import json
import sys
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import anyio
import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp.types import TextContent
from python_agent_tools_core.core.exception import PythonAgentToolsError
from python_agent_tools_core.services.project import PROJECT_ROOT_VARIABLE
from python_agent_tools_core.testing.projects import ProjectBuilder

from python_facts_mcp.app import server

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from mcp.types import CallToolResult, ListToolsResult

FACTS_TOOL = 'collect_python_facts'
CALLS_TOOL = 'map_python_calls'
CITATIONS_TOOL = 'check_citations'
ENVELOPE_KEYS = frozenset({
    'budget',
    'degraded',
    'detail',
    'result',
    'tokens',
    'truncated',
    'workspace',
})
SHOP_WORKSPACE = MappingProxyType({
    'source_roots': ['src'],
    'fallback_diagnostics': [],
    'unindexed_packages': [],
})
SHOP = MappingProxyType({
    'pyproject.toml': '[project]\nname = "shop"\nrequires-python = ">=3.14"\n',
    'src/shop/__init__.py': '',
    'src/shop/pricing.py': 'def price(total: int) -> int:\n    return total\n',
    'src/shop/cli.py': (
        'from shop.pricing import price\n\n\ndef main() -> int:\n    return price(0)\n'
    ),
    'REVIEW.md': '- src/shop/pricing.py:1 `def price(total: int) -> int:`\n',
})


@dataclass(slots=True, kw_only=True, frozen=True)
class CallCase:
    tool: str
    arguments: Mapping[str, object]


SHOP_CALLS = (
    CallCase(tool=FACTS_TOOL, arguments=MappingProxyType({'paths': ['src']})),
    CallCase(tool=CALLS_TOOL, arguments=MappingProxyType({'paths': ['src']})),
    CallCase(tool=CITATIONS_TOOL, arguments=MappingProxyType({'path': 'REVIEW.md'})),
)


class UnexpectedContentError(PythonAgentToolsError):
    def __init__(self, *, kind: str) -> None:
        self.kind = kind
        super().__init__(f'the tool replied with {kind}, not text')


class ToolCallFailedError(PythonAgentToolsError):
    def __init__(self, *, tool: str, message: str) -> None:
        self.tool = tool
        self.message = message
        super().__init__(f'{tool} failed: {message}')


def build_project(path: Path, files: Mapping[str, str]) -> Path:
    builder = ProjectBuilder(root=path)
    for relative, text in files.items():
        builder.write(relative, text)

    return path


def text_of(result: CallToolResult) -> str:
    block = result.content[0]
    if not isinstance(block, TextContent):
        raise UnexpectedContentError(kind=type(block).__name__)

    return block.text


def document_of(result: CallToolResult) -> dict[str, Any]:
    return json.loads(text_of(result))


async def request_call(tool: str, arguments: dict[str, Any]) -> CallToolResult:
    async with Client(server) as client:
        return await client.call_tool(tool, arguments)


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectClient:
    declared: str | None

    def call(self, tool: str, arguments: dict[str, Any]) -> CallToolResult:
        with pytest.MonkeyPatch.context() as environment:
            environment.delenv(PROJECT_ROOT_VARIABLE, raising=False)
            if self.declared is not None:
                environment.setenv(PROJECT_ROOT_VARIABLE, self.declared)

            return anyio.run(request_call, tool, arguments)

    def read(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = self.call(tool, arguments)
        if result.is_error:
            raise ToolCallFailedError(tool=tool, message=text_of(result))

        return document_of(result)


async def list_served_tools() -> tuple[str | None, ListToolsResult]:
    async with Client(server) as client:
        return client.instructions, await client.list_tools()


def find_input_schemas() -> dict[str, dict[str, Any]]:
    _, listed = anyio.run(list_served_tools)
    return {tool.name: tool.input_schema for tool in listed.tools}


@dataclass(slots=True, kw_only=True, frozen=True)
class StartedServer:
    name: str | None
    tools: frozenset[str]
    document: dict[str, Any]


async def start_server(root: Path) -> StartedServer:
    parameters = StdioServerParameters(
        command=sys.executable,
        args=['-m', 'python_facts_mcp'],
        env={PROJECT_ROOT_VARIABLE: str(root)},
    )
    async with Client(parameters) as client:
        listed = await client.list_tools()
        result = await client.call_tool(CITATIONS_TOOL, {'path': 'REVIEW.md'})
        info = client.server_info
        name = info.name if info else None
        return StartedServer(
            name=name,
            tools=frozenset(tool.name for tool in listed.tools),
            document=document_of(result),
        )
