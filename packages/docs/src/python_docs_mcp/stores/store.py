"""Read-through caches whose fills belong to the server, not to the first caller.

A CachedLoader serves a single event loop; worker threads must not access an instance.
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import anyio

from python_docs_mcp.core.exception import (
    FillInterruptedError,
    FillTimeoutError,
    VersionNotPublishedError,
)

if TYPE_CHECKING:
    from collections.abc import Hashable

    from anyio.abc import TaskGroup
    from cachetools import TTLCache

    from python_docs_mcp.core.interfaces import Loader


def clone_failure(error: Exception) -> Exception:
    clone = type(error).__new__(type(error))
    clone.args = error.args
    clone.__dict__.update(error.__dict__)
    if '__notes__' in error.__dict__:
        clone.__notes__ = list(error.__notes__)
    clone.__cause__ = error
    return clone


@dataclass(frozen=True, slots=True, kw_only=True)
class FillSucceeded[V]:
    value: V


@dataclass(frozen=True, slots=True, kw_only=True)
class FillFailed:
    error: Exception


@dataclass(slots=True, kw_only=True, eq=False)
class PendingFill[V]:
    done: anyio.Event = field(default_factory=anyio.Event)
    outcome: FillSucceeded[V] | FillFailed | None = None

    def result(self) -> V:
        if isinstance(self.outcome, FillSucceeded):
            return self.outcome.value

        if isinstance(self.outcome, FillFailed):
            raise clone_failure(self.outcome.error)

        raise FillInterruptedError


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class CachedLoader[K: Hashable, V]:
    values: TTLCache[K, V]
    misses: TTLCache[K, VersionNotPublishedError]
    loader: Loader[K, V]
    fills: TaskGroup
    fill_timeout_seconds: float
    pending: dict[K, PendingFill[V]] = field(default_factory=dict)

    def peek(self, key: K) -> V | None:
        return self.values.get(key)

    async def get(self, key: K) -> V:
        if (value := self.values.get(key)) is not None:
            return value
        if (miss := self.misses.get(key)) is not None:
            raise clone_failure(miss)
        pending = self.pending.get(key)
        if pending is None:
            pending = self.start_fill(key)
        await pending.done.wait()
        return pending.result()

    def start_fill(self, key: K) -> PendingFill[V]:
        pending = PendingFill[V]()
        self.pending[key] = pending
        self.fills.start_soon(self.fill, key, pending)
        return pending

    async def fill(self, key: K, pending: PendingFill[V]) -> None:
        try:
            pending.outcome = await self.load_within_deadline(key)
        except Exception as error:  # noqa: BLE001 - every waiter receives the failure through its PendingFill
            pending.outcome = FillFailed(error=error)
        finally:
            self.settle(key, pending)

    async def load_within_deadline(self, key: K) -> FillSucceeded[V]:
        try:
            with anyio.fail_after(self.fill_timeout_seconds):
                return FillSucceeded(value=await self.loader.load(key))
        except TimeoutError as error:
            raise FillTimeoutError(seconds=self.fill_timeout_seconds) from error

    def settle(self, key: K, pending: PendingFill[V]) -> None:
        self.pending.pop(key, None)
        self.remember(key, pending.outcome)
        pending.done.set()

    def fits(self, value: V) -> bool:
        return self.values.getsizeof(value) <= self.values.maxsize

    def remember(self, key: K, outcome: FillSucceeded[V] | FillFailed | None) -> None:
        if isinstance(outcome, FillSucceeded) and self.fits(outcome.value):
            self.values[key] = outcome.value

        if isinstance(outcome, FillFailed) and isinstance(outcome.error, VersionNotPublishedError):
            self.misses[key] = outcome.error
