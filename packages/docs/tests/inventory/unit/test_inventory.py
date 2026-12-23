"""Bounded inventory expansion and symbol indexing."""

import zlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.schemas.version import PythonVersion
from python_docs_mcp.core.exception import (
    CorruptInventoryError,
    EmptyInventoryError,
    InventoryEntryLimitError,
    InventoryTooLargeError,
    MalformedInventoryError,
    UnsupportedInventoryError,
)
from python_docs_mcp.schemas.settings import Settings
from python_docs_mcp.services.inventory import parse_inventory
from python_docs_mcp.testing.samples import (
    DOCS_VERSION,
    INDEXED_NAMES,
    STANDARD_ENTRIES,
    InventoryEntry,
    inventory_bytes,
    inventory_plaintext,
)

if TYPE_CHECKING:
    from python_docs_mcp.core.exception import DocumentationToolsError

ESCAPING_ENTRY = InventoryEntry(name='escape', uri='../2.7/library/os.html#$')
FOREIGN_SCOPE_ENTRY = InventoryEntry(name='guide', uri='howto/logging.html#$', indexed=False)
HEADER = inventory_plaintext(()).removesuffix(b'\n')


@dataclass(slots=True, kw_only=True, frozen=True)
class RejectedInventory:
    name: str
    content: bytes
    error: type[DocumentationToolsError]
    limits: dict[str, int]


TOO_MANY_UNUSABLE = RejectedInventory(
    name='too-many-unusable',
    content=inventory_bytes((*STANDARD_ENTRIES, ESCAPING_ENTRY)),
    error=MalformedInventoryError,
    limits={},
)
EMPTY = RejectedInventory(
    name='empty',
    content=inventory_bytes((FOREIGN_SCOPE_ENTRY,)),
    error=EmptyInventoryError,
    limits={},
)
OLD_HEADER = RejectedInventory(
    name='header',
    content=b'# Sphinx inventory version 1\n',
    error=UnsupportedInventoryError,
    limits={},
)
CORRUPT = RejectedInventory(
    name='corrupt',
    content=HEADER + b'\nnot zlib',
    error=CorruptInventoryError,
    limits={},
)
TRUNCATED = RejectedInventory(
    name='truncated',
    content=HEADER + b'\n' + zlib.compress(b'x' * 4096)[:-4],
    error=CorruptInventoryError,
    limits={},
)
TOO_MANY_BYTES = RejectedInventory(
    name='bytes',
    content=inventory_bytes(),
    error=InventoryTooLargeError,
    limits={'inventory_max_bytes': 64},
)
TOO_MANY_ENTRIES = RejectedInventory(
    name='entries',
    content=inventory_bytes(),
    error=InventoryEntryLimitError,
    limits={'inventory_max_entries': 2},
)


class TestParseInventory:
    version = PythonVersion(text=DOCS_VERSION)
    rejected_inventories = st.sampled_from((
        TOO_MANY_UNUSABLE,
        EMPTY,
        OLD_HEADER,
        CORRUPT,
        TRUNCATED,
        TOO_MANY_BYTES,
        TOO_MANY_ENTRIES,
    ))

    @pytest.fixture
    def settings(self) -> Settings:
        return Settings()

    def test_indexes_python_symbols_in_indexed_sections(self, settings: Settings) -> None:
        index = parse_inventory(inventory_bytes(), self.version, settings)
        assert set(index.symbols) == INDEXED_NAMES

    def test_expands_dollar_uris_to_the_symbol_anchor(self, settings: Settings) -> None:
        index = parse_inventory(inventory_bytes(), self.version, settings)
        url = index.symbols['object.__getattr__'].source_url
        assert (
            url.text == 'https://docs.python.org/3.13/reference/datamodel.html#object.__getattr__'
        )

    def test_skips_a_tolerable_share_of_unusable_entries(self) -> None:
        tolerant = Settings(max_malformed_entry_ratio=0.5)
        content = inventory_bytes((*STANDARD_ENTRIES, ESCAPING_ENTRY))
        index = parse_inventory(content, self.version, tolerant)
        assert 'escape' not in index.symbols

    @given(scenario=rejected_inventories)
    @example(scenario=TOO_MANY_UNUSABLE).via('too-many-unusable')
    @example(scenario=EMPTY).via('empty')
    @example(scenario=OLD_HEADER).via('header')
    @example(scenario=CORRUPT).via('corrupt')
    @example(scenario=TRUNCATED).via('truncated')
    @example(scenario=TOO_MANY_BYTES).via('bytes')
    @example(scenario=TOO_MANY_ENTRIES).via('entries')
    def test_rejects_unusable_inventories(self, *, scenario: RejectedInventory) -> None:
        settings = Settings.model_validate(scenario.limits)
        with pytest.raises(scenario.error):
            parse_inventory(scenario.content, self.version, settings)
