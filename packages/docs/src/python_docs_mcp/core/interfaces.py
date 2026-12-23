"""Protocols shared by every layer."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from datetime import datetime

    from python_agent_tools_core.schemas.version import PythonVersion

    from python_docs_mcp.lifespan import ServerConfig, ServerState
    from python_docs_mcp.schemas.domain_types import Symbol
    from python_docs_mcp.schemas.settings import Settings
    from python_docs_mcp.services.documentation_service import DocumentationService
    from python_docs_mcp.services.matching import SymbolCatalog


@runtime_checkable
class ClockInterface(Protocol):
    def now(self) -> datetime: ...

    def epoch_now(self) -> float: ...

    def timestamp(self) -> int: ...

    def monotonic(self) -> float: ...


@runtime_checkable
class Loader[K, V](Protocol):
    async def load(self, key: K, /) -> V: ...


@runtime_checkable
class InventoryStore(Protocol):
    def read(self, version: PythonVersion) -> bytes | None: ...

    def write(self, version: PythonVersion, content: bytes) -> None: ...


@runtime_checkable
class ProgressReporter(Protocol):
    async def report(self, read: int, total: int | None) -> None: ...


@runtime_checkable
class ConfigProvider(Protocol):
    def provide_config(self) -> ServerConfig: ...


@runtime_checkable
class ConfigRegistry(ConfigProvider, Protocol):
    def override(self, provider: ConfigProvider) -> AbstractContextManager[None]: ...


@runtime_checkable
class ServiceRegistry(Protocol):
    def attach(self, state: ServerState) -> AbstractContextManager[None]: ...

    def get_state(self) -> ServerState | None: ...

    def get_service(self) -> DocumentationService | None: ...


@runtime_checkable
class DocumentationCatalogs(Protocol):
    @property
    def settings(self) -> Settings: ...

    async def catalog(self, version: PythonVersion) -> SymbolCatalog: ...

    async def section(self, symbol: Symbol) -> str: ...
