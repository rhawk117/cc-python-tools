from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import anyio
import pytest
from cachetools import TTLCache
from python_docs_mcp.core.exception import (
    FillTimeoutError,
    RetrievalFailedError,
    VersionNotPublishedError,
)
from python_docs_mcp.stores.store import CachedLoader

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from anyio.abc import TaskGroup
    from python_docs_mcp.core.exception import (
        DocumentationToolsError,
    )
    from python_docs_mcp.testing.clock import FakeClock

KEY = 'key'


def create_open_gate() -> anyio.Event:
    gate = anyio.Event()
    gate.set()
    return gate


@dataclass(slots=True, kw_only=True)
class RecordingLoader:
    gate: anyio.Event = field(default_factory=create_open_gate)
    started: anyio.Event = field(default_factory=anyio.Event)
    failure: Exception | None = None
    calls: int = 0

    async def load(self, key: str) -> str:
        self.calls += 1
        self.started.set()
        await self.gate.wait()
        if self.failure is not None:
            raise self.failure
        return f'value:{key}'


@pytest.fixture
async def fills() -> AsyncGenerator[TaskGroup]:
    async with anyio.create_task_group() as group:
        yield group
        group.cancel_scope.cancel()


@dataclass(slots=True, kw_only=True, frozen=True)
class Collector:
    cache: CachedLoader[str, str]
    outcomes: list[str | DocumentationToolsError] = field(default_factory=list)

    async def collect(self) -> None:
        try:
            self.outcomes.append(await self.cache.get(KEY))
        except (RetrievalFailedError, VersionNotPublishedError) as error:
            self.outcomes.append(error)


@dataclass(slots=True, kw_only=True, frozen=True)
class LoaderHarness:
    loader: RecordingLoader
    cache: CachedLoader[str, str]
    collector: Collector


@dataclass(slots=True, kw_only=True, frozen=True)
class LoaderHarnessFactory:
    fills: TaskGroup
    clock: FakeClock

    def create(
        self, *, gated: bool = False, failure: Exception | None = None, value_capacity: int = 64
    ) -> LoaderHarness:
        loader = RecordingLoader(failure=failure)
        if gated:
            loader.gate = anyio.Event()
        timer = self.clock.monotonic
        cache: CachedLoader[str, str] = CachedLoader(
            values=TTLCache(maxsize=value_capacity, ttl=60, timer=timer, getsizeof=len),
            misses=TTLCache(maxsize=8, ttl=300, timer=timer),
            loader=loader,
            fills=self.fills,
            fill_timeout_seconds=0.5,
        )
        return LoaderHarness(loader=loader, cache=cache, collector=Collector(cache=cache))


@pytest.fixture
def harnesses(fills: TaskGroup, clock: FakeClock) -> LoaderHarnessFactory:
    return LoaderHarnessFactory(fills=fills, clock=clock)


class TestCachedLoader:
    async def outcome(self, cache: CachedLoader[str, str]) -> str | DocumentationToolsError:
        try:
            return await cache.get(KEY)
        except (RetrievalFailedError, VersionNotPublishedError) as error:
            return error

    async def test_concurrent_callers_share_one_fill(self, harnesses: LoaderHarnessFactory) -> None:
        harness = harnesses.create(gated=True)
        async with anyio.create_task_group() as callers:
            for _ in range(5):
                callers.start_soon(harness.collector.collect)
            await harness.loader.started.wait()
            harness.loader.gate.set()
        assert Counter(harness.collector.outcomes) == Counter({f'value:{KEY}': 5})
        assert harness.loader.calls == 1

    async def test_an_abandoning_caller_does_not_cancel_the_fill(
        self, harnesses: LoaderHarnessFactory
    ) -> None:
        harness = harnesses.create(gated=True)
        with anyio.move_on_after(0.01):
            await harness.cache.get(KEY)
        harness.loader.gate.set()
        value = await harness.cache.get(KEY)
        assert value == f'value:{KEY}'
        assert harness.loader.calls == 1

    async def test_a_cached_value_is_served_without_loading(
        self, harnesses: LoaderHarnessFactory
    ) -> None:
        harness = harnesses.create()
        first = await harness.cache.get(KEY)
        second = await harness.cache.get(KEY)
        assert first == f'value:{KEY}'
        assert second == f'value:{KEY}'
        assert harness.loader.calls == 1

    async def test_a_value_is_loaded_again_after_its_ttl(
        self, harnesses: LoaderHarnessFactory, clock: FakeClock
    ) -> None:
        harness = harnesses.create()
        await harness.cache.get(KEY)
        clock.advance(61)
        await harness.cache.get(KEY)
        assert harness.loader.calls == 2

    async def test_a_permanent_miss_is_remembered_until_the_miss_ttl(
        self, harnesses: LoaderHarnessFactory, clock: FakeClock
    ) -> None:
        failure = VersionNotPublishedError(version='3.99')
        harness = harnesses.create(failure=failure)
        first = await self.outcome(harness.cache)
        second = await self.outcome(harness.cache)
        calls_inside = harness.loader.calls
        clock.advance(301)
        await self.outcome(harness.cache)
        assert type(first) is VersionNotPublishedError
        assert type(second) is VersionNotPublishedError
        assert str(first) == str(failure)
        assert str(second) == str(failure)
        assert calls_inside == 1
        assert harness.loader.calls == 2

    async def test_a_transient_failure_is_retried(self, harnesses: LoaderHarnessFactory) -> None:
        failure = RetrievalFailedError(url='https://x')
        harness = harnesses.create(failure=failure)
        first = await self.outcome(harness.cache)
        second = await self.outcome(harness.cache)
        assert type(first) is RetrievalFailedError
        assert type(second) is RetrievalFailedError
        assert str(first) == str(failure)
        assert str(second) == str(failure)
        assert harness.loader.calls == 2

    async def test_a_non_documentation_error_fails_only_its_own_key(
        self, harnesses: LoaderHarnessFactory
    ) -> None:
        failure = RuntimeError('boom')
        harness = harnesses.create(failure=failure)
        with pytest.raises(RuntimeError) as raised:
            await harness.cache.get(KEY)
        harness.loader.failure = None
        other = await harness.cache.get('other')
        assert raised.value.__cause__ is failure
        assert str(raised.value) == str(failure)
        assert other == 'value:other'

    async def test_an_oversized_value_is_served_but_not_cached(
        self, harnesses: LoaderHarnessFactory
    ) -> None:
        harness = harnesses.create(value_capacity=4)
        first = await harness.cache.get(KEY)
        second = await harness.cache.get(KEY)
        assert first == f'value:{KEY}'
        assert second == f'value:{KEY}'
        assert harness.loader.calls == 2

    async def test_a_fill_stops_at_its_own_deadline(self, harnesses: LoaderHarnessFactory) -> None:
        harness = harnesses.create(gated=True)
        with pytest.raises(FillTimeoutError):
            await harness.cache.get(KEY)


class TestFailureIdentity:
    async def failure(self, cache: CachedLoader[str, str]) -> DocumentationToolsError:
        try:
            await cache.get(KEY)
        except (RetrievalFailedError, VersionNotPublishedError) as error:
            return error
        raise AssertionError

    async def test_waiters_on_a_failed_fill_receive_distinct_errors(
        self, harnesses: LoaderHarnessFactory
    ) -> None:
        harness = harnesses.create(gated=True, failure=RetrievalFailedError(url='https://x'))
        async with anyio.create_task_group() as callers:
            callers.start_soon(harness.collector.collect)
            callers.start_soon(harness.collector.collect)
            await harness.loader.started.wait()
            harness.loader.gate.set()
        first, second = harness.collector.outcomes
        assert first is not second
        assert type(first) is type(second)
        assert str(first) == str(second)
        assert isinstance(first, RetrievalFailedError)
        assert first.url == 'https://x'
        assert isinstance(second, RetrievalFailedError)
        assert second.url == 'https://x'
        assert harness.loader.calls == 1

    async def test_calls_answered_from_the_misses_cache_receive_distinct_errors(
        self, harnesses: LoaderHarnessFactory
    ) -> None:
        harness = harnesses.create(failure=VersionNotPublishedError(version='3.99'))
        await self.failure(harness.cache)
        first = await self.failure(harness.cache)
        second = await self.failure(harness.cache)
        assert first is not second
        assert type(first) is type(second)
        assert str(first) == str(second)
        assert isinstance(first, VersionNotPublishedError)
        assert first.version == '3.99'
        assert isinstance(second, VersionNotPublishedError)
        assert second.version == '3.99'

    async def test_a_note_added_to_one_clone_does_not_reach_the_original_or_other_clones(
        self, harnesses: LoaderHarnessFactory
    ) -> None:
        original = VersionNotPublishedError(version='3.99')
        original.add_note('original')
        harness = harnesses.create(failure=original)
        first = await self.failure(harness.cache)
        second = await self.failure(harness.cache)
        first.add_note('first')
        [original_note] = original.__notes__
        [second_note] = second.__notes__
        assert original_note == 'original'
        assert second_note == 'original'
        assert first.__notes__ == ['original', 'first']
