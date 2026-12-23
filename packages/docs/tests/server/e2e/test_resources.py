import re
from typing import TYPE_CHECKING

import pytest
from mcp import Client
from mcp.shared.exceptions import MCPError
from mcp.types import TextContent, TextResourceContents
from python_docs_mcp.app import python_docs
from python_docs_mcp.lifespan import ServiceOptions
from python_docs_mcp.services.completions import RESOURCE_URI
from python_docs_mcp.testing.docs_site import DocsSite
from python_docs_mcp.testing.samples import (
    DOCS_VERSION,
    FILLER_SENTENCE,
    OS_PATH_PAGE,
    standard_pages,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from python_docs_mcp.testing.server import ServerHarness

READ_TOOL = 'read_python_docs'
NEXT_OFFSET = re.compile(r'offset=(\d+)')


@pytest.fixture
def long_site() -> DocsSite:
    pages = standard_pages()
    long_page = OS_PATH_PAGE.replace(FILLER_SENTENCE * 40, FILLER_SENTENCE * 400)
    pages[f'/{DOCS_VERSION}/library/os.path.html'] = long_page.encode()
    return DocsSite(pages=pages)


@pytest.fixture
async def long_client(harness: ServerHarness, long_site: DocsSite) -> AsyncGenerator[Client]:
    async with harness.connect(options=ServiceOptions(transport=long_site.transport())) as client:
        assert isinstance(client, Client)
        yield client


class TestTemplate:
    async def test_the_template_is_listed(self, client: Client) -> None:
        listed = await client.list_resource_templates()
        assert [template.uri_template for template in listed.resource_templates] == [RESOURCE_URI]

    async def test_the_template_description_is_the_function_docstring(self, client: Client) -> None:
        listed = await client.list_resource_templates()
        assert [template.description for template in listed.resource_templates] == [
            python_docs.__doc__
        ]

    async def test_an_unknown_symbol_is_a_resource_error(self, client: Client) -> None:
        with pytest.raises(MCPError, match='Unknown symbol'):
            await client.read_resource(f'python-docs://{DOCS_VERSION}/os.path.nope')


class TestPaging:
    uri = f'python-docs://{DOCS_VERSION}/os.path'

    async def read_resource_text(self, client: Client, uri: str) -> str:
        resource = await client.read_resource(uri)
        content = resource.contents[0]
        assert isinstance(content, TextResourceContents)
        return content.text

    async def read_tool_text(self, client: Client, offset: int) -> str:
        arguments = {
            'model_params': {'version': DOCS_VERSION, 'symbol': 'os.path', 'offset': offset}
        }
        tool = await client.call_tool(READ_TOOL, arguments)
        page = tool.content[0]
        assert isinstance(page, TextContent)
        return page.text

    def drop_footer(self, text: str) -> str:
        return text.rpartition('\n\n')[0]

    async def test_a_short_section_is_one_page_that_ends(self, client: Client) -> None:
        text = await self.read_resource_text(client, self.uri)
        assert text.splitlines()[-1].startswith('End of section')

    async def test_each_next_offset_reproduces_the_tool_pages_to_the_end(
        self, long_client: Client
    ) -> None:
        pages: list[tuple[str, str]] = []
        resource = ''
        offset = 0
        while offset is not None:
            resource = await self.read_resource_text(long_client, f'{self.uri}?offset={offset}')
            tool = await self.read_tool_text(long_client, offset)
            pages.append((self.drop_footer(resource), self.drop_footer(tool)))
            following = NEXT_OFFSET.search(resource.splitlines()[-1])
            offset = int(following.group(1)) if following else None
        assert len(pages) > 1
        assert resource.splitlines()[-1].startswith('End of section')
        differing = {(resource, tool) for resource, tool in pages if resource != tool}
        assert not differing

    async def test_the_footer_names_the_next_resource_uri(self, long_client: Client) -> None:
        text = await self.read_resource_text(long_client, self.uri)
        assert f'read {self.uri}?offset=' in text.splitlines()[-1]

    async def test_an_offset_past_the_section_end_is_a_resource_error(self, client: Client) -> None:
        with pytest.raises(MCPError, match='past the end of the section'):
            await client.read_resource(f'{self.uri}?offset=1000000')

    async def test_a_malformed_offset_is_a_resource_error_without_raw_validation_text(
        self, client: Client
    ) -> None:
        with pytest.raises(MCPError, match='offset must be ') as raised:
            await client.read_resource(f'{self.uri}?offset=-1')
        assert 'pydantic' not in raised.value.error.message

    async def test_a_non_numeric_offset_is_a_resource_error_without_raw_validation_text(
        self, client: Client
    ) -> None:
        with pytest.raises(MCPError, match='offset must be ') as raised:
            await client.read_resource(f'{self.uri}?offset=abc')
        assert 'pydantic' not in raised.value.error.message
