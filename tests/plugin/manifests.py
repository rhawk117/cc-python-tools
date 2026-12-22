"""Readers for the plugin's JSON manifest files."""

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def read_json_file(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text('utf-8'))


@dataclass(slots=True, frozen=True, kw_only=True)
class PluginManifestFile:
    path: Path
    contents: Mapping[str, Any]

    @classmethod
    def read(cls, path: Path) -> Self:
        return cls(path=path, contents=read_json_file(path))

    def required_key(self, key: str) -> Any:
        return self.contents[key]


@dataclass(slots=True, frozen=True, kw_only=True)
class PluginInventory:
    manifest: PluginManifestFile
    docs_mcp: PluginManifestFile
