from typing import TYPE_CHECKING

import pytest
from python_docs_mcp.lifespan import ServiceOptions
from python_docs_mcp.testing.docs_site import DocsSite
from python_docs_mcp.testing.samples import standard_pages

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from mcp import Client
    from python_docs_mcp.testing.server import ServerHarness


@pytest.fixture
def site() -> DocsSite:
    return DocsSite(pages=standard_pages())


@pytest.fixture
async def client(harness: ServerHarness, site: DocsSite) -> AsyncGenerator[Client]:
    async with harness.connect(options=ServiceOptions(transport=site.transport())) as client:
        yield client
