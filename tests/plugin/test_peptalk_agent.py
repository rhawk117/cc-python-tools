"""Pin the peptalk plugin agent to its settings and to the docs server's tool names."""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_docs_mcp.app import server

from plugin.frontmatter import read_frontmatter

if TYPE_CHECKING:
    from plugin.frontmatter import Frontmatter
    from plugin.manifests import PluginInventory


PLUGIN_ROOT = Path(__file__).parents[2]


@dataclass(slots=True, kw_only=True, frozen=True)
class SettingCase:
    key: str
    expected: str


def read_peptalk_frontmatter() -> Frontmatter:
    return read_frontmatter(PLUGIN_ROOT.joinpath('agents', 'peptalk.md'))


class TestPeptalkAgent:
    setting_cases = st.sampled_from((
        SettingCase(key='name', expected='peptalk'),
        SettingCase(key='model', expected='haiku'),
        SettingCase(key='effort', expected='high'),
        SettingCase(key='maxTurns', expected='20'),
    ))

    @pytest.fixture
    def frontmatter(self) -> Frontmatter:
        return read_peptalk_frontmatter()

    @pytest.fixture
    def tool_prefix(self, claude_plugin: PluginInventory) -> str:
        plugin_name = claude_plugin.manifest.required_key('name')
        server_name = next(iter(claude_plugin.docs_mcp.required_key('mcpServers')))
        return f'mcp__plugin_{plugin_name}_{server_name}__'

    @given(case=setting_cases)
    def test_setting_is_pinned(self, *, case: SettingCase) -> None:
        assert read_peptalk_frontmatter().fields[case.key] == case.expected

    def test_agent_declares_no_inline_mcp_servers(self, frontmatter: Frontmatter) -> None:
        assert 'mcpServers' not in frontmatter.fields, (
            'Claude Code ignores mcpServers in plugin agents; list the plugin server tools instead'
        )

    async def test_agent_lists_every_docs_server_tool(
        self, frontmatter: Frontmatter, tool_prefix: str
    ) -> None:
        listed = await server.list_tools()
        assert frontmatter.select_mcp_tools(tool_prefix) == {tool.name for tool in listed}
