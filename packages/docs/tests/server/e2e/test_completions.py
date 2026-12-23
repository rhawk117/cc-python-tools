from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from mcp.types import CompletionArgument, PromptReference, ResourceTemplateReference
from python_agent_tools_core.services.project import PROJECT_ROOT_VARIABLE
from python_docs_mcp.app import complete_documentation
from python_docs_mcp.core.exception import ServiceUnavailableError
from python_docs_mcp.lifespan import ServiceOptions
from python_docs_mcp.services.completions import RESOURCE_URI
from python_docs_mcp.stores.disk_cache import DATA_DIRECTORY_VARIABLE, create_inventory_store
from python_docs_mcp.testing.docs_site import DocsSite
from python_docs_mcp.testing.samples import DOCS_VERSION, InventoryEntry, inventory_bytes

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
    from pathlib import Path

    from mcp import Client
    from python_agent_tools_core.schemas.version import PythonVersion
    from python_docs_mcp.lifespan import ServerConfig
    from python_docs_mcp.testing.server import ServerHarness

TEMPLATE = ResourceTemplateReference(uri=RESOURCE_URI)


async def complete(client: Client, name: str, value: str, resolved: dict[str, str]) -> list[str]:
    result = await client.complete(TEMPLATE, {'name': name, 'value': value}, resolved)
    return result.completion.values


@pytest.fixture
async def loaded_client(client: Client) -> Client:
    await client.read_resource(f'python-docs://{DOCS_VERSION}/os.path')
    return client


@pytest.fixture
async def floor_client(
    harness: ServerHarness, site: DocsSite, tmp_path: Path
) -> AsyncGenerator[Client]:
    tmp_path.joinpath('pyproject.toml').write_text(
        '[project]\nrequires-python = ">=3.12"\n', encoding='utf-8'
    )
    options = ServiceOptions(transport=site.transport())
    environment = {PROJECT_ROOT_VARIABLE: str(tmp_path)}
    async with harness.connect(options=options, environment=environment) as client:
        yield client


class TestVersionCompletions:
    async def test_the_whole_window_is_offered_without_a_prefix(self, client: Client) -> None:
        values = await complete(client, 'version', '', {})
        assert values == [f'3.{minor}' for minor in range(10, 16)]

    async def test_the_typed_prefix_filters_the_window(self, client: Client) -> None:
        assert await complete(client, 'version', '3.1', {}) == [f'3.1{n}' for n in range(6)]

    async def test_the_project_floor_comes_first(self, floor_client: Client) -> None:
        values = await complete(floor_client, 'version', '', {})
        assert values[:2] == ['3.12', '3.10']

    async def test_another_template_gets_no_values(self, client: Client) -> None:
        other = ResourceTemplateReference(uri='other://{version}')
        result = await client.complete(other, {'name': 'version', 'value': ''})
        assert result.completion.values == []

    async def test_a_prompt_reference_gets_no_values(self, client: Client) -> None:
        result = await client.complete(
            PromptReference(name='anything'), {'name': 'version', 'value': ''}
        )
        assert result.completion.values == []


class TestOffsetCompletions:
    async def test_the_first_page_is_offered(self, client: Client) -> None:
        assert await complete(client, 'offset', '', {'version': DOCS_VERSION}) == ['0']

    async def test_a_prefix_that_is_not_zero_offers_nothing(self, client: Client) -> None:
        assert await complete(client, 'offset', '5', {}) == []


class TestSymbolCompletions:
    @pytest.fixture
    def cold_site(self) -> DocsSite:
        return DocsSite(pages={})

    @pytest.fixture
    async def disk_client(
        self, harness: ServerHarness, site: DocsSite, cold_site: DocsSite, tmp_path: Path
    ) -> AsyncGenerator[Client]:
        store = create_inventory_store({DATA_DIRECTORY_VARIABLE: str(tmp_path)}, 3600)
        warm = ServiceOptions(transport=site.transport(), store=store)
        async with harness.connect(options=warm) as client:
            await client.read_resource(f'python-docs://{DOCS_VERSION}/os.path')

        cold = ServiceOptions(transport=cold_site.transport(), store=store)
        async with harness.connect(options=cold) as client:
            yield client

    async def test_nothing_is_loaded_so_nothing_is_offered_and_nothing_is_fetched(
        self, client: Client, site: DocsSite
    ) -> None:
        values = await complete(client, 'symbol', 'os', {'version': DOCS_VERSION})
        assert not values
        assert not site.requested_urls

    async def test_a_loaded_inventory_supplies_the_symbols(self, loaded_client: Client) -> None:
        values = await complete(loaded_client, 'symbol', 'os.path.', {'version': DOCS_VERSION})
        first, second = values
        assert first == 'os.path.isfile'
        assert second == 'os.path.join'

    async def test_another_version_stays_empty(self, loaded_client: Client) -> None:
        values = await complete(loaded_client, 'symbol', 'os', {'version': '3.12'})
        assert not values

    async def test_an_inventory_in_the_disk_store_is_used_without_the_network(
        self, disk_client: Client, cold_site: DocsSite
    ) -> None:
        values = await complete(disk_client, 'symbol', 'os.path.j', {'version': DOCS_VERSION})
        [name] = values
        assert name == 'os.path.join'
        assert not cold_site.requested_urls


@dataclass(frozen=True, slots=True, kw_only=True)
class ExpiredEntryStore:
    def read(self, version: PythonVersion) -> bytes | None: ...

    def write(self, version: PythonVersion, content: bytes) -> None: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class BulkInventoryStore:
    symbol_count: int

    def read(self, version: PythonVersion) -> bytes | None:
        if version.text != DOCS_VERSION:
            return None

        entries = [
            InventoryEntry(name=f'bulk.symbol{number}', uri='library/bulk.html#$')
            for number in range(self.symbol_count)
        ]
        return inventory_bytes(entries)

    def write(self, version: PythonVersion, content: bytes) -> None: ...


class TestCompletionCap:
    symbol_count = 150
    cap = 100

    @pytest.fixture
    async def bulk_client(self, harness: ServerHarness, site: DocsSite) -> AsyncGenerator[Client]:
        store = BulkInventoryStore(symbol_count=self.symbol_count)
        options = ServiceOptions(transport=site.transport(), store=store)
        async with harness.connect(options=options) as client:
            yield client

    async def test_more_matches_than_the_cap_return_the_cap_and_flag_more(
        self, bulk_client: Client
    ) -> None:
        result = await bulk_client.complete(
            TEMPLATE, {'name': 'symbol', 'value': 'bulk.'}, {'version': DOCS_VERSION}
        )
        assert len(result.completion.values) == self.cap
        assert result.completion.has_more is True


class TestExpiredEntryRace:
    @pytest.fixture
    async def expired_client(
        self, harness: ServerHarness, site: DocsSite
    ) -> AsyncGenerator[Client]:
        options = ServiceOptions(transport=site.transport(), store=ExpiredEntryStore())
        async with harness.connect(options=options) as client:
            yield client

    async def test_an_expired_stored_entry_yields_no_values_and_no_request(
        self, expired_client: Client, site: DocsSite
    ) -> None:
        values = await complete(expired_client, 'symbol', 'os', {'version': DOCS_VERSION})
        assert not values
        assert not site.requested_urls


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class ForbiddenConfigProvider:
    def provide_config(self) -> ServerConfig:
        message = 'a completion must not read the configuration again'
        raise AssertionError(message)


class TestCompletionFromLifespanState:
    async def test_a_completion_reads_no_configuration_after_startup(
        self, harness: ServerHarness, loaded_client: Client
    ) -> None:
        with harness.registry.override(ForbiddenConfigProvider()):
            assert await complete(loaded_client, 'version', '3.1', {}) == [
                f'3.1{n}' for n in range(6)
            ]
            symbols = await complete(
                loaded_client, 'symbol', 'os.path.j', {'version': DOCS_VERSION}
            )
        assert symbols == ['os.path.join']


class TestCompletionWithoutService:
    async def test_a_completion_with_no_service_attached_is_a_domain_error(self) -> None:
        argument = CompletionArgument(name='symbol', value='os')
        with pytest.raises(ServiceUnavailableError):
            await complete_documentation(TEMPLATE, argument, None)
