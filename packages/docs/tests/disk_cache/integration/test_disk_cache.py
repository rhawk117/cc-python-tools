import os
import stat
from dataclasses import dataclass, field
from io import BytesIO
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.schemas.version import PythonVersion, create_python_version
from python_docs_mcp.lifespan import ServiceOptions, open_documentation_service
from python_docs_mcp.schemas.settings import Settings
from python_docs_mcp.stores.disk_cache import (
    CACHE_DIRECTORY,
    DATA_DIRECTORY_VARIABLE,
    create_inventory_store,
)
from python_docs_mcp.testing.clock import FakeClock
from python_docs_mcp.testing.docs_site import DocsSite
from python_docs_mcp.testing.samples import DOCS_VERSION, standard_pages

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from python_docs_mcp.core.interfaces import InventoryStore
    from python_docs_mcp.testing.server import ServerHarness

SUFFIXES = frozenset({'.inv', '.sha256'})
INVENTORY_PATH = f'/{DOCS_VERSION}/objects.inv'


@dataclass(slots=True, kw_only=True, frozen=True)
class ClosingFails:
    descriptor: int

    def __enter__(self) -> BytesIO:
        return BytesIO()

    def __exit__(self, *_: object) -> None:
        os.close(self.descriptor)
        message = 'close failed'
        raise OSError(message)


def failing_close(descriptor: int, mode: str) -> ClosingFails:
    assert mode == 'wb'
    return ClosingFails(descriptor=descriptor)


@dataclass(slots=True, kw_only=True, frozen=True)
class FailingOpen:
    opened: list[int] = field(default_factory=list)

    def open(self, descriptor: int, mode: str) -> BytesIO:
        assert mode == 'wb'
        self.opened.append(descriptor)
        message = 'open failed'
        raise OSError(message)


def make_version(text: str) -> PythonVersion:
    version = create_python_version(text)
    assert isinstance(version, PythonVersion)
    return version


TTL_SECONDS = 60.0
VERSION = make_version(DOCS_VERSION)
CONTENT = b'inventory bytes'


@pytest.fixture
def data_directory(tmp_path: Path) -> Path:
    return tmp_path.joinpath('plugin-data')


@pytest.fixture
def store(data_directory: Path, clock: FakeClock) -> InventoryStore:
    environment = {DATA_DIRECTORY_VARIABLE: str(data_directory)}
    return create_inventory_store(environment, TTL_SECONDS, clock)


def cached_files(data_directory: Path) -> list[Path]:
    return sorted(path for path in data_directory.rglob('*') if path.is_file())


def data_file_of(data_directory: Path) -> Path:
    return next(path for path in cached_files(data_directory) if path.suffix == '.inv')


class TestInventoryStore:
    def test_written_bytes_are_read_back(
        self, store: InventoryStore, data_directory: Path, clock: FakeClock
    ) -> None:
        store.write(VERSION, CONTENT)
        clock.set_epoch(data_file_of(data_directory).stat().st_mtime)
        assert store.read(VERSION) == CONTENT

    def test_an_unknown_version_is_absent(self, store: InventoryStore) -> None:
        assert store.read(VERSION) is None

    def test_every_cache_path_stays_inside_the_data_directory(
        self, store: InventoryStore, data_directory: Path
    ) -> None:
        store.write(VERSION, CONTENT)
        written = cached_files(data_directory)
        assert written
        root = data_directory.resolve()
        escaped = {path for path in written if not path.resolve().is_relative_to(root)}
        assert not escaped

    @pytest.fixture
    def unset_store(self, clock: FakeClock) -> InventoryStore:
        return create_inventory_store({}, TTL_SECONDS, clock)

    def test_an_unset_data_directory_writes_nothing(
        self, unset_store: InventoryStore, tmp_path: Path
    ) -> None:
        unset_store.write(VERSION, CONTENT)
        assert unset_store.read(VERSION) is None
        assert list(tmp_path.iterdir()) == []


class TestRejectedEntries:
    @pytest.fixture
    def data_file(self, store: InventoryStore, data_directory: Path) -> Path:
        store.write(VERSION, CONTENT)
        return data_file_of(data_directory)

    def assert_read_misses_and_deletes(self, store: InventoryStore, data_directory: Path) -> None:
        assert store.read(VERSION) is None
        assert cached_files(data_directory) == []

    def test_a_truncated_copy_is_deleted(
        self, store: InventoryStore, data_directory: Path, data_file: Path
    ) -> None:
        data_file.write_bytes(CONTENT[:4])
        self.assert_read_misses_and_deletes(store, data_directory)

    def test_a_same_length_tampered_copy_is_deleted(
        self, store: InventoryStore, data_directory: Path, data_file: Path
    ) -> None:
        data_file.write_bytes(b'x' * len(CONTENT))
        self.assert_read_misses_and_deletes(store, data_directory)

    def test_a_copy_older_than_the_ttl_is_deleted(
        self, store: InventoryStore, data_directory: Path, data_file: Path, clock: FakeClock
    ) -> None:
        file_age_seconds = TTL_SECONDS + 1
        clock.set_epoch(data_file.stat().st_mtime + file_age_seconds)
        self.assert_read_misses_and_deletes(store, data_directory)


class TestEntryAge:
    stamp = 1_700_000_000
    future_ages = st.integers(min_value=1, max_value=10**6)
    fresh_ages = st.integers(min_value=0, max_value=int(TTL_SECONDS))

    def read_entry_aged(self, root: Path, age_seconds: int) -> bytes | None:
        environment = {DATA_DIRECTORY_VARIABLE: str(root)}
        clock = FakeClock()
        store = create_inventory_store(environment, TTL_SECONDS, clock)
        store.write(VERSION, CONTENT)
        data_file = data_file_of(root)
        os.utime(data_file, (self.stamp, self.stamp))
        clock.set_epoch(self.stamp + age_seconds)
        return store.read(VERSION)

    @given(age_seconds=future_ages)
    def test_an_entry_stamped_in_the_future_is_stale_and_deleted(
        self, tmp_path_factory: pytest.TempPathFactory, *, age_seconds: int
    ) -> None:
        root = tmp_path_factory.mktemp('future')
        assert self.read_entry_aged(root, -age_seconds) is None
        assert cached_files(root) == []

    @given(age_seconds=fresh_ages)
    @example(age_seconds=0)
    @example(age_seconds=int(TTL_SECONDS))
    def test_an_entry_within_the_ttl_is_fresh(
        self, tmp_path_factory: pytest.TempPathFactory, *, age_seconds: int
    ) -> None:
        root = tmp_path_factory.mktemp('fresh')
        assert self.read_entry_aged(root, age_seconds) == CONTENT


@pytest.fixture
def cache_directory(data_directory: Path) -> Path:
    return data_directory.joinpath(CACHE_DIRECTORY)


class TestFailingHandle:
    @pytest.fixture
    def close_fails(self) -> Iterator[None]:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(os, 'fdopen', failing_close)
            yield

    @pytest.fixture
    def failing_open(self) -> FailingOpen:
        return FailingOpen()

    @pytest.fixture
    def open_fails(self, failing_open: FailingOpen) -> Iterator[None]:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(os, 'fdopen', failing_open.open)
            yield

    @pytest.mark.usefixtures('close_fails')
    def test_a_failing_close_leaves_no_temporary_file(
        self, store: InventoryStore, cache_directory: Path
    ) -> None:
        store.write(VERSION, CONTENT)
        assert list(cache_directory.iterdir()) == []

    @pytest.mark.usefixtures('open_fails')
    def test_a_failing_handle_open_closes_the_descriptor_and_leaves_no_temporary_file(
        self, store: InventoryStore, cache_directory: Path, failing_open: FailingOpen
    ) -> None:
        store.write(VERSION, CONTENT)
        assert len(failing_open.opened) == 1
        with pytest.raises(OSError, match='Bad file descriptor'):
            os.fstat(failing_open.opened[0])
        assert list(cache_directory.iterdir()) == []


class TestUnusableDataDirectory:
    @pytest.fixture
    def read_only_root(self, data_directory: Path) -> Iterator[Path]:
        data_directory.mkdir()
        data_directory.chmod(stat.S_IRUSR | stat.S_IXUSR)
        yield data_directory
        data_directory.chmod(stat.S_IRWXU)

    @pytest.fixture
    def read_only_store(self, read_only_root: Path) -> InventoryStore:
        environment = {DATA_DIRECTORY_VARIABLE: str(read_only_root)}
        return create_inventory_store(environment, TTL_SECONDS)

    @pytest.fixture
    def directory_at_entry(self, cache_directory: Path) -> None:
        cache_directory.joinpath(f'{DOCS_VERSION}.inv').mkdir(parents=True)

    def test_a_read_only_directory_swallows_the_write_and_reads_a_miss(
        self, read_only_store: InventoryStore, read_only_root: Path
    ) -> None:
        read_only_store.write(VERSION, CONTENT)
        assert read_only_store.read(VERSION) is None
        assert list(read_only_root.rglob('*')) == []

    @pytest.mark.usefixtures('directory_at_entry')
    def test_a_failed_replace_leaves_no_temporary_file(
        self, store: InventoryStore, cache_directory: Path
    ) -> None:
        store.write(VERSION, CONTENT)
        leftovers = [path for path in cache_directory.iterdir() if path.suffix not in SUFFIXES]
        assert leftovers == []

    @pytest.mark.usefixtures('directory_at_entry')
    def test_an_unreadable_entry_is_a_miss(self, store: InventoryStore) -> None:
        assert store.read(VERSION) is None

    async def test_a_search_still_returns_matches_from_the_network(
        self, harness: ServerHarness, read_only_store: InventoryStore
    ) -> None:
        site = DocsSite(pages=standard_pages())
        options = ServiceOptions(transport=site.transport(), store=read_only_store)
        async with harness.connect(options=options) as client:
            result = await client.call_tool(
                'search_python_docs',
                {'model_params': {'version': DOCS_VERSION, 'query': 'os.path.join'}},
            )
        assert not result.is_error
        assert site.request_count(INVENTORY_PATH) == 1


class TestRestartedServer:
    @pytest.fixture
    def environment(self, tmp_path: Path) -> dict[str, str]:
        return {DATA_DIRECTORY_VARIABLE: str(tmp_path)}

    async def search_after_restart(self, environment: dict[str, str]) -> DocsSite:
        site = DocsSite(pages=standard_pages())
        settings = Settings()
        store = create_inventory_store(environment, settings.cache_ttl_seconds)
        options = ServiceOptions(transport=site.transport(), store=store)
        async with open_documentation_service(settings, options) as service:
            catalog = await service.catalog(VERSION)
            assert catalog
        return site

    async def test_a_second_run_serves_the_inventory_from_disk(
        self, environment: dict[str, str]
    ) -> None:
        first = await self.search_after_restart(environment)
        second = await self.search_after_restart(environment)
        assert first.request_count(INVENTORY_PATH) == 1
        assert second.request_count(INVENTORY_PATH) == 0
