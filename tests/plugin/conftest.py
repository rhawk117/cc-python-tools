"""
Plugin Level & Repository Tests, not for application tests
"""

from typing import TYPE_CHECKING

import pytest

from plugin.manifests import PluginInventory, PluginManifestFile

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def claude_plugin(repository_root: Path) -> PluginInventory:
    plugin_paths = {
        'manifest': repository_root.joinpath('.claude-plugin', 'plugin.json'),
        'docs_mcp': repository_root.joinpath('mcp-servers', 'python-docs-mcp.json'),
    }
    plugin_files = {key: PluginManifestFile.read(path) for key, path in plugin_paths.items()}
    return PluginInventory(**plugin_files)
