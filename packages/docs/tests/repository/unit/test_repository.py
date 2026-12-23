from dataclasses import dataclass

import anyio
import httpx2
import pytest
from python_agent_tools_core.schemas.version import PythonVersion, create_python_version
from python_docs_mcp.adapters.http_client import documentation_http_client
from python_docs_mcp.adapters.progress import ProgressBoard
from python_docs_mcp.core.exception import (
    DownloadTooLargeError,
    PageNotFoundError,
    RetrievalFailedError,
    UpstreamStatusError,
    VersionNotPublishedError,
)
from python_docs_mcp.schemas.domain_types import DocumentationUrl, create_documentation_url
from python_docs_mcp.schemas.settings import Settings
from python_docs_mcp.stores.repository import DocumentationSource, inventory_url
from python_docs_mcp.testing.docs_site import DocsSite
from python_docs_mcp.testing.samples import DOCS_VERSION, standard_pages

PAGE_PATH = '/3.13/library/os.path.html'
REDIRECT_TARGET = 'https://example.com/elsewhere'


def make_url(text: str) -> DocumentationUrl:
    url = create_documentation_url(text)
    assert isinstance(url, DocumentationUrl)
    return url


def make_version(text: str) -> PythonVersion:
    version = create_python_version(text)
    assert isinstance(version, PythonVersion)
    return version


@dataclass(slots=True, kw_only=True, frozen=True)
class SourceHarness:
    site: DocsSite
    source: DocumentationSource


def create_source(client: httpx2.AsyncClient, settings: Settings) -> DocumentationSource:
    return DocumentationSource(
        client=client,
        downloads=anyio.CapacityLimiter(settings.download_concurrency),
        settings=settings,
        board=ProgressBoard(),
    )


def create_harness(site: DocsSite, settings: Settings) -> SourceHarness:
    client = documentation_http_client(settings, site.transport())
    return SourceHarness(site=site, source=create_source(client, settings))


def refuse(request: httpx2.Request) -> httpx2.Response:
    message = 'refused'
    raise httpx2.ConnectError(message, request=request)


class TestInventoryUrl:
    def test_url_points_at_the_version_inventory(self) -> None:
        assert (
            inventory_url(make_version('3.13')).text == 'https://docs.python.org/3.13/objects.inv'
        )


class TestFetch:
    page_url = make_url(f'https://docs.python.org{PAGE_PATH}')
    body = b'<html>os.path</html>'

    @pytest.fixture
    def settings(self) -> Settings:
        return Settings(download_max_bytes=64, download_chunk_bytes=16)

    @pytest.fixture
    def harness(self, settings: Settings) -> SourceHarness:
        site = DocsSite(
            pages={PAGE_PATH: self.body, '/3.13/big.html': b'x' * 65},
            redirects={'https://docs.python.org/3.13/moved.html': REDIRECT_TARGET},
        )
        return create_harness(site, settings)

    @pytest.fixture
    def refused_source(self, settings: Settings) -> DocumentationSource:
        client = documentation_http_client(settings, httpx2.MockTransport(refuse))
        return create_source(client, settings)

    async def test_success_returns_the_body(self, harness: SourceHarness) -> None:
        assert await harness.source.fetch(self.page_url) == self.body

    async def test_not_found_is_page_not_found(self, harness: SourceHarness) -> None:
        with pytest.raises(PageNotFoundError):
            await harness.source.fetch(make_url('https://docs.python.org/3.13/missing.html'))

    async def test_redirect_is_an_upstream_status_and_not_followed(
        self, harness: SourceHarness
    ) -> None:
        with pytest.raises(UpstreamStatusError):
            await harness.source.fetch(make_url('https://docs.python.org/3.13/moved.html'))
        assert harness.site.requested_origins() == {('https', 'docs.python.org')}

    async def test_oversized_body_is_cut_off(self, harness: SourceHarness) -> None:
        with pytest.raises(DownloadTooLargeError):
            await harness.source.fetch(make_url('https://docs.python.org/3.13/big.html'))

    async def test_transport_failure_names_the_url(
        self, refused_source: DocumentationSource
    ) -> None:
        with pytest.raises(RetrievalFailedError, match=self.page_url.text):
            await refused_source.fetch(self.page_url)


class TestFetchInventory:
    version = make_version(DOCS_VERSION)

    @pytest.fixture
    def published_harness(self) -> SourceHarness:
        return create_harness(DocsSite(pages=standard_pages()), Settings())

    @pytest.fixture
    def unpublished_harness(self) -> SourceHarness:
        return create_harness(DocsSite(pages={}), Settings())

    async def test_the_inventory_bytes_are_fetched(self, published_harness: SourceHarness) -> None:
        harness = published_harness
        content = await harness.source.fetch_inventory(self.version)
        assert content == standard_pages()[f'/{DOCS_VERSION}/objects.inv']
        assert harness.site.request_count(f'/{DOCS_VERSION}/objects.inv') == 1

    async def test_unpublished_version_is_named(self, unpublished_harness: SourceHarness) -> None:
        with pytest.raises(VersionNotPublishedError, match=DOCS_VERSION):
            await unpublished_harness.source.fetch_inventory(self.version)


class TestLimiter:
    @pytest.fixture
    def limited_source(self) -> DocumentationSource:
        settings = Settings(download_concurrency=2)
        return create_source(documentation_http_client(settings), settings)

    def test_the_download_limiter_is_sized_by_settings(
        self, limited_source: DocumentationSource
    ) -> None:
        assert limited_source.downloads.total_tokens == 2
