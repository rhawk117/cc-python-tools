"""Pin the peptalk plugin agent to its settings and to the docs server's tool names."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from python_docs_mcp.app import server

if TYPE_CHECKING:
    from pathlib import Path

    from plugin.conftest import PluginInventory

FRONTMATTER_FENCE = '---'


@dataclass(slots=True, kw_only=True, frozen=True)
class AgentFrontmatter:
    fields: dict[str, str]

    @property
    def tool_names(self) -> frozenset[str]:
        return frozenset(name.strip() for name in self.fields['tools'].split(','))

    def select_mcp_tools(self, prefix: str) -> frozenset[str]:
        return frozenset(
            name.removeprefix(prefix) for name in self.tool_names if name.startswith(prefix)
        )


def read_field(line: str) -> tuple[str, str]:
    key, _, value = line.partition(':')
    return key.strip(), value.strip()


def read_frontmatter(path: Path) -> AgentFrontmatter:
    lines = path.read_text('utf-8').splitlines()
    end = lines.index(FRONTMATTER_FENCE, 1)
    return AgentFrontmatter(fields=dict(map(read_field, lines[1:end])))


def peptalk_setting_cases() -> pytest.MarkDecorator:
    return pytest.mark.parametrize(
        ('key', 'expected'),
        [
            pytest.param('name', 'peptalk', id='name'),
            pytest.param('model', 'haiku', id='model'),
            pytest.param('effort', 'high', id='effort'),
            pytest.param('maxTurns', '20', id='max-turns'),
        ],
    )


class TestPeptalkAgent:
    agent_path = ('agents', 'peptalk.md')

    @pytest.fixture
    def frontmatter(self, repository_root: Path) -> AgentFrontmatter:
        return read_frontmatter(repository_root.joinpath(*self.agent_path))

    @pytest.fixture
    def tool_prefix(self, claude_plugin: PluginInventory) -> str:
        plugin_name = claude_plugin.manifest.required_key('name')
        server_name = next(iter(claude_plugin.docs_mcp.required_key('mcpServers')))
        return f'mcp__plugin_{plugin_name}_{server_name}__'

    @peptalk_setting_cases()
    def test_setting_is_pinned(
        self, frontmatter: AgentFrontmatter, key: str, expected: str
    ) -> None:
        assert frontmatter.fields[key] == expected

    def test_agent_declares_no_inline_mcp_servers(self, frontmatter: AgentFrontmatter) -> None:
        assert 'mcpServers' not in frontmatter.fields, (
            'Claude Code ignores mcpServers in plugin agents; list the plugin server tools instead'
        )

    async def test_agent_lists_every_docs_server_tool(
        self, frontmatter: AgentFrontmatter, tool_prefix: str
    ) -> None:
        listed = await server.list_tools()
        assert frontmatter.select_mcp_tools(tool_prefix) == {tool.name for tool in listed}
