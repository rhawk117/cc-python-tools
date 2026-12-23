import anyio
import httpx2
import pytest
from python_docs_mcp.testing.docs_site import DocsSite


async def record_download(site: DocsSite, url: str, received: list[bytes]) -> None:
    async with httpx2.AsyncClient(transport=site.transport()) as client:
        response = await client.get(url)
    received.append(response.content)


class TestDocsSite:
    path = '/page.html'
    body = b'0123456789' * 100
    url = f'https://docs.python.org{path}'
    bound_seconds = 5
    settle_seconds = 0.05

    @pytest.fixture
    def plain_site(self) -> DocsSite:
        return DocsSite(pages={self.path: self.body})

    @pytest.fixture
    def held_site(self) -> DocsSite:
        return DocsSite(pages={self.path: self.body}, held=self.path)

    async def download(self, site: DocsSite) -> bytes:
        async with httpx2.AsyncClient(transport=site.transport()) as client:
            response = await client.get(self.url)
        return response.content

    async def test_unheld_site_serves_the_full_body(self, plain_site: DocsSite) -> None:
        assert await self.download(plain_site) == self.body

    async def test_held_download_waits_for_release_then_delivers_the_full_body(
        self, held_site: DocsSite
    ) -> None:
        received: list[bytes] = []
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(record_download, held_site, self.url, received)
            with anyio.fail_after(self.bound_seconds):
                await held_site.wait_until_hold_engaged()
            await anyio.sleep(self.settle_seconds)
            assert received == []
            held_site.release()
        assert received == [self.body]
