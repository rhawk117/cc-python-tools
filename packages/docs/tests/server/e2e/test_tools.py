import json
from collections import Counter
from typing import TYPE_CHECKING, Any

import anyio
import httpx2
import pytest
from mcp import Client
from mcp.types import TextContent
from python_agent_tools_core.services.project import PROJECT_ROOT_VARIABLE
from python_docs_mcp.lifespan import ServiceOptions
from python_docs_mcp.schemas.settings import Settings
from python_docs_mcp.testing.docs_site import DocsSite
from python_docs_mcp.testing.samples import DOCS_VERSION, standard_pages

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
    from pathlib import Path

    from mcp.types import CallToolResult, Tool
    from python_docs_mcp.testing.server import ServerHarness

SEARCH_TOOL = 'search_python_docs'
READ_TOOL = 'read_python_docs'


async def stalled(request: httpx2.Request) -> httpx2.Response:
    await anyio.sleep(10)
    return httpx2.Response(httpx2.codes.OK, request=request)


def first_text(result: CallToolResult) -> str:
    block = result.content[0]
    assert isinstance(block, TextContent)
    return block.text


def argument_definition(tool: Tool) -> dict[str, Any]:
    reference = tool.input_schema['properties']['model_params']['$ref']
    _, _, definition_name = reference.rpartition('/')
    return tool.input_schema['$defs'][definition_name]


def argument_fields(tool: Tool) -> dict[str, Any]:
    return argument_definition(tool)['properties']


@pytest.fixture
async def client(harness: ServerHarness) -> AsyncGenerator[Client]:
    site = DocsSite(pages=standard_pages())
    options = ServiceOptions(transport=site.transport())
    async with harness.connect(options=options) as client:
        assert isinstance(client, Client)
        yield client


@pytest.fixture
async def stalled_client(harness: ServerHarness) -> AsyncGenerator[Client]:
    options = ServiceOptions(transport=httpx2.MockTransport(stalled))
    settings = Settings(call_timeout_seconds=0.05)
    async with harness.connect(settings=settings, options=options) as client:
        assert isinstance(client, Client)
        yield client


@pytest.fixture
async def floor_client(harness: ServerHarness, tmp_path: Path) -> AsyncGenerator[Client]:
    tmp_path.joinpath('pyproject.toml').write_text(
        '[project]\nrequires-python = ">=3.13"\n', encoding='utf-8'
    )
    site = DocsSite(pages=standard_pages())
    options = ServiceOptions(transport=site.transport())
    environment = {PROJECT_ROOT_VARIABLE: str(tmp_path)}
    async with harness.connect(options=options, environment=environment) as client:
        assert isinstance(client, Client)
        yield client


class TestListing:
    async def test_exactly_the_two_documentation_tools_are_listed(self, client: Client) -> None:
        listed = await client.list_tools()
        names = Counter(tool.name for tool in listed.tools)
        assert names == Counter([READ_TOOL, SEARCH_TOOL])

    async def test_both_tools_advertise_read_only_idempotent_open_world(
        self, client: Client
    ) -> None:
        listed = await client.list_tools()
        hints = [
            (tool.annotations.read_only_hint, tool.annotations.idempotent_hint)
            + (tool.annotations.open_world_hint,)
            for tool in listed.tools
            if tool.annotations is not None
        ]
        assert Counter(hints) == Counter({(True, True, True): 2})

    async def test_both_tools_carry_a_title_and_the_always_load_meta(self, client: Client) -> None:
        listed = await client.list_tools()
        titles = {tool.name: tool.title for tool in listed.tools}
        assert titles == {SEARCH_TOOL: 'Search Python docs', READ_TOOL: 'Read Python docs'}
        first, second = listed.tools
        assert first.meta == {'anthropic/alwaysLoad': True}
        assert second.meta == {'anthropic/alwaysLoad': True}

    async def test_the_search_limit_is_bounded_and_defaults_to_ten(self, client: Client) -> None:
        listed = await client.list_tools()
        search = next(tool for tool in listed.tools if tool.name == SEARCH_TOOL)
        limit = argument_fields(search)['limit']
        assert limit['maximum'] == 30
        assert limit['default'] == 10

    async def test_a_search_limit_above_thirty_is_rejected(self, client: Client) -> None:
        arguments = {'model_params': {'version': DOCS_VERSION, 'query': 'os.path', 'limit': 31}}
        result = await client.call_tool(SEARCH_TOOL, arguments)
        assert result.is_error


class TestCalls:
    async def test_search_returns_structured_content_and_the_same_json_text(
        self, client: Client
    ) -> None:
        result = await client.call_tool(
            SEARCH_TOOL, {'model_params': {'version': DOCS_VERSION, 'query': 'os.path'}}
        )
        structured = result.structured_content
        assert structured is not None
        assert result.is_error is False
        assert structured['query'] == 'os.path'
        assert structured == json.loads(first_text(result))

    async def test_search_without_a_limit_returns_at_most_ten_matches(self, client: Client) -> None:
        result = await client.call_tool(
            SEARCH_TOOL, {'model_params': {'version': DOCS_VERSION, 'query': 'o'}}
        )
        structured = result.structured_content
        assert structured is not None
        assert len(structured['matches']) <= 10

    async def test_read_frames_the_page_with_a_header_and_a_footer(self, client: Client) -> None:
        arguments = {
            'model_params': {'version': DOCS_VERSION, 'symbol': 'os.path', 'max_chars': 500}
        }
        result = await client.call_tool(READ_TOOL, arguments)
        lines = first_text(result).splitlines()
        assert lines[0].startswith('os.path (module) | Python 3.13')
        assert 'offset=' in lines[-1]

    async def test_the_last_page_marks_the_end_of_the_section(self, client: Client) -> None:
        arguments = {'model_params': {'version': DOCS_VERSION, 'symbol': 'os.path.isfile'}}
        result = await client.call_tool(READ_TOOL, arguments)
        assert first_text(result).splitlines()[-1].startswith('End of section')

    async def test_an_unknown_symbol_is_a_tool_error_with_its_message(self, client: Client) -> None:
        arguments = {'model_params': {'version': DOCS_VERSION, 'symbol': 'os.path.nope'}}
        result = await client.call_tool(READ_TOOL, arguments)
        assert result.is_error is True
        assert 'Unknown symbol' in first_text(result)
        assert first_text(result) != f'Error executing tool {READ_TOOL}'

    async def test_an_offset_past_the_section_end_is_a_tool_error_with_its_message(
        self, client: Client
    ) -> None:
        arguments = {
            'model_params': {
                'version': DOCS_VERSION,
                'symbol': 'os.path.isfile',
                'offset': 1_000_000,
            }
        }
        result = await client.call_tool(READ_TOOL, arguments)
        assert result.is_error is True
        assert 'past the end of the section' in first_text(result)

    async def test_a_call_past_its_deadline_is_a_tool_error(self, stalled_client: Client) -> None:
        arguments = {'model_params': {'version': DOCS_VERSION, 'query': 'os.path'}}
        result = await stalled_client.call_tool(SEARCH_TOOL, arguments)
        assert result.is_error is True
        assert 'deadline' in first_text(result)

    async def test_a_read_past_its_deadline_is_a_tool_error(self, stalled_client: Client) -> None:
        arguments = {'model_params': {'version': DOCS_VERSION, 'symbol': 'os.path'}}
        result = await stalled_client.call_tool(READ_TOOL, arguments)
        assert result.is_error is True
        assert 'deadline' in first_text(result)

    async def test_a_search_for_an_unpublished_version_is_a_tool_error_with_its_message(
        self, client: Client
    ) -> None:
        result = await client.call_tool(
            SEARCH_TOOL, {'model_params': {'version': '3.9', 'query': 'os.path'}}
        )
        assert result.is_error is True
        assert 'documentation is not published' in first_text(result)

    async def test_the_tool_inputs_exclude_the_injected_service(self, client: Client) -> None:
        listed = await client.list_tools()
        properties = {tool.name: set(argument_fields(tool)) for tool in listed.tools}
        assert properties == {
            SEARCH_TOOL: {'version', 'query', 'limit'},
            READ_TOOL: {'version', 'symbol', 'offset', 'max_chars'},
        }


class TestVersionDefault:
    async def test_the_version_input_is_optional_with_its_description_and_pattern(
        self, client: Client
    ) -> None:
        listed = await client.list_tools()
        for tool in listed.tools:
            version = argument_fields(tool)['version']
            variants = version.get('anyOf', [version])
            text = next(variant for variant in variants if variant.get('type') == 'string')
            assert 'version' not in argument_definition(tool).get('required', []), tool.name
            assert {'type': 'null'} in variants, tool.name
            assert 'lower bound of the project' in text['description'], tool.name
            assert text['pattern'].startswith('^'), tool.name

    async def test_a_search_without_version_reads_the_project_floor(
        self, floor_client: Client
    ) -> None:
        result = await floor_client.call_tool(SEARCH_TOOL, {'model_params': {'query': 'os.path'}})
        structured = result.structured_content
        assert structured is not None
        assert result.is_error is False
        assert structured['python_version'] == DOCS_VERSION

    async def test_a_read_without_version_reads_the_project_floor(
        self, floor_client: Client
    ) -> None:
        result = await floor_client.call_tool(
            READ_TOOL, {'model_params': {'symbol': 'os.path', 'max_chars': 500}}
        )
        assert first_text(result).startswith('os.path (module) | Python 3.13')

    async def test_an_explicit_version_wins_over_the_floor(self, floor_client: Client) -> None:
        arguments = {'model_params': {'version': '3.9', 'symbol': 'os.path'}}
        result = await floor_client.call_tool(READ_TOOL, arguments)
        assert result.is_error is True
        assert '3.13' not in first_text(result)

    async def test_no_floor_is_a_tool_error_asking_for_version(self, client: Client) -> None:
        arguments = {'model_params': {'query': 'os.path', 'symbol': 'os.path'}}
        succeeded: set[str] = set()
        silent: set[str] = set()
        for tool in (SEARCH_TOOL, READ_TOOL):
            result = await client.call_tool(tool, arguments)
            if not result.is_error:
                succeeded.add(tool)
            if 'Pass version' not in first_text(result):
                silent.add(tool)
        assert not succeeded
        assert not silent
