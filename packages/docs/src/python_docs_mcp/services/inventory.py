"""Bounded expansion and parsing of Sphinx objects.inv into a version's symbol index."""

import zlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from urllib.parse import urljoin

from sphobjinv import Inventory

from python_docs_mcp.core.exception import (
    CorruptInventoryError,
    EmptyInventoryError,
    InventoryEntryLimitError,
    InventoryTooLargeError,
    MalformedInventoryError,
    UnparseableInventoryError,
    UnsupportedInventoryError,
)
from python_docs_mcp.schemas.domain_types import (
    DocumentationUrl,
    Symbol,
    SymbolIndex,
    ambiguous_url_violation,
    create_documentation_url,
    documentation_base_url,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from python_agent_tools_core.schemas.version import PythonVersion
    from sphobjinv import DataObjStr

    from python_docs_mcp.schemas.settings import Settings


SPHINX_HEADER_LINES = 4
SPHINX_INVENTORY_MAGIC = b'# Sphinx inventory version 2'


@dataclass(frozen=True, slots=True, kw_only=True)
class InflatedBody:
    content: bytes
    has_unread_input: bool
    is_complete: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class InventoryPolicy:
    settings: Settings

    def get_header_problem(self, header: list[bytes]) -> UnsupportedInventoryError | None:
        if len(header) != SPHINX_HEADER_LINES or header[0] != SPHINX_INVENTORY_MAGIC:
            return UnsupportedInventoryError()

        return None

    def get_inflated_body_problem(
        self, body: InflatedBody
    ) -> InventoryTooLargeError | CorruptInventoryError | None:
        if len(body.content) > self.settings.inventory_max_bytes or body.has_unread_input:
            return InventoryTooLargeError(limit=self.settings.inventory_max_bytes)

        if not body.is_complete:
            return CorruptInventoryError()

        return None

    def get_entry_count_problem(self, body: bytes) -> InventoryEntryLimitError | None:
        entry_count = body.count(b'\n') + int(bool(body) and not body.endswith(b'\n'))
        if entry_count > self.settings.inventory_max_entries:
            return InventoryEntryLimitError(limit=self.settings.inventory_max_entries)

        return None

    def get_malformed_entries_problem(
        self, *, malformed: int, total: int
    ) -> MalformedInventoryError | None:
        if malformed > self.settings.max_malformed_entry_ratio * total:
            return MalformedInventoryError(malformed=malformed, total=total)

        return None

    def get_no_symbols_problem(self, symbols: dict[str, Symbol]) -> EmptyInventoryError | None:
        if not symbols:
            return EmptyInventoryError()

        return None


def inflate_inventory_body(compressed: bytes, policy: InventoryPolicy) -> bytes:
    decoder = zlib.decompressobj()
    try:
        content = decoder.decompress(compressed, policy.settings.inventory_max_bytes + 1)
    except zlib.error as error:
        raise CorruptInventoryError from error
    body = InflatedBody(
        content=content,
        has_unread_input=bool(decoder.unconsumed_tail),
        is_complete=decoder.eof and not decoder.unused_data,
    )
    if body_problem := policy.get_inflated_body_problem(body):
        raise body_problem
    return body.content


def expand_inventory(content: bytes, policy: InventoryPolicy) -> bytes:
    *header, compressed = content.split(b'\n', SPHINX_HEADER_LINES)
    if header_problem := policy.get_header_problem(header):
        raise header_problem
    body = inflate_inventory_body(compressed, policy)
    if entry_count_problem := policy.get_entry_count_problem(body):
        raise entry_count_problem
    return b'\n'.join([*header, body])


def load_inventory(plaintext: bytes) -> Inventory:
    try:
        return cast('Callable[..., Inventory]', Inventory)(plaintext=plaintext)
    except (ValueError, TypeError, AttributeError, UnicodeError) as error:
        raise UnparseableInventoryError from error


def expanded_uri(entry: DataObjStr) -> str:
    uri = str(entry.uri)
    if not uri.endswith('$'):
        return uri
    return uri.removesuffix('$') + str(entry.name)


def entry_url(entry: DataObjStr, version: PythonVersion) -> DocumentationUrl | None:
    uri = expanded_uri(entry)
    if ambiguous_url_violation(uri) is not None:
        return None

    url = create_documentation_url(urljoin(documentation_base_url(version), uri))
    if not isinstance(url, DocumentationUrl):
        return None

    if url.version != version:
        return None

    return url


def is_indexed(url: DocumentationUrl, settings: Settings) -> bool:
    return url.page_path.partition('/')[0] in settings.indexed_sections


def located_symbols(
    entries: Iterable[DataObjStr], version: PythonVersion, policy: InventoryPolicy
) -> dict[str, Symbol]:
    python_entries = [entry for entry in entries if entry.domain == 'py']
    urls = [entry_url(entry, version) for entry in python_entries]
    malformed_problem = policy.get_malformed_entries_problem(
        malformed=urls.count(None), total=len(python_entries)
    )
    if malformed_problem:
        raise malformed_problem
    return {
        entry.name: Symbol(name=entry.name, kind=entry.role, source_url=url)
        for entry, url in zip(python_entries, urls, strict=True)
        if url is not None and is_indexed(url, policy.settings)
    }


def parse_inventory(content: bytes, version: PythonVersion, settings: Settings) -> SymbolIndex:
    policy = InventoryPolicy(settings=settings)
    inventory = load_inventory(expand_inventory(content, policy))
    symbols = located_symbols(inventory.objects, version, policy)
    if symbols_problem := policy.get_no_symbols_problem(symbols):
        raise symbols_problem
    return SymbolIndex(documentation_version=str(inventory.version), symbols=symbols)
