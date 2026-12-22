"""Pin the reader and reviewer agents to their tools and to the facts server's tool names."""

from typing import TYPE_CHECKING

import pytest
from python_facts_mcp.server import server

from plugin.conftest import PluginManifestFile
from plugin.frontmatter import read_frontmatter

if TYPE_CHECKING:
    from pathlib import Path

    from plugin.conftest import PluginInventory
    from plugin.frontmatter import Frontmatter

EDITING_TOOLS = frozenset({'Edit', 'Write', 'NotebookEdit'})
REVIEWER_FORBIDDEN_TOOLS = frozenset({'Bash', 'Edit', 'Write', 'NotebookEdit'})


def select_mcp_tool_names(frontmatter: Frontmatter) -> frozenset[str]:
    return frozenset(name for name in frontmatter.tool_names if name.startswith('mcp__'))


class TestReviewAgents:
    @pytest.fixture
    def reader(self, repository_root: Path) -> Frontmatter:
        return read_frontmatter(repository_root.joinpath('agents', 'python-reader.md'))

    @pytest.fixture
    def reviewer(self, repository_root: Path) -> Frontmatter:
        return read_frontmatter(repository_root.joinpath('agents', 'python-reviewer.md'))

    @pytest.fixture
    def facts_tool_prefix(self, claude_plugin: PluginInventory, repository_root: Path) -> str:
        plugin_name = claude_plugin.manifest.required_key('name')
        facts_mcp = PluginManifestFile.read(
            repository_root.joinpath('mcp-servers', 'python-facts-mcp.json')
        )
        server_name = next(iter(facts_mcp.required_key('mcpServers')))
        return f'mcp__plugin_{plugin_name}_{server_name}__'

    async def test_reader_lists_every_facts_tool(
        self, reader: Frontmatter, facts_tool_prefix: str
    ) -> None:
        listed = await server.list_tools()
        expected = {facts_tool_prefix + tool.name for tool in listed}
        assert select_mcp_tool_names(reader) == expected

    async def test_reviewer_lists_only_a_facts_tool_the_server_provides(
        self, reviewer: Frontmatter, facts_tool_prefix: str
    ) -> None:
        listed = await server.list_tools()
        provided = {tool.name for tool in listed}
        expected = {facts_tool_prefix + name for name in {'check_citations'} & provided}
        assert select_mcp_tool_names(reviewer) == expected

    def test_reader_has_no_editing_tool(self, reader: Frontmatter) -> None:
        assert reader.tool_names.isdisjoint(EDITING_TOOLS)

    def test_reviewer_has_no_shell_or_editing_tool(self, reviewer: Frontmatter) -> None:
        assert reviewer.tool_names.isdisjoint(REVIEWER_FORBIDDEN_TOOLS)

    def test_reviewer_runs_on_sonnet(self, reviewer: Frontmatter) -> None:
        assert reviewer.fields['model'] == 'sonnet'


class TestReviewSkill:
    record_step = '## 7. Record and write the report'
    choice_step = '## 8. Ask which to fix'

    @pytest.fixture
    def record_step_lines(self, repository_root: Path) -> list[str]:
        lines = (
            repository_root
            .joinpath('skills', 'review-python', 'SKILL.md')
            .read_text('utf-8')
            .splitlines()
        )
        return lines[lines.index(self.record_step) : lines.index(self.choice_step)]

    def test_report_is_finished_only_when_check_citations_passes(
        self, record_step_lines: list[str]
    ) -> None:
        gates = [
            line
            for line in record_step_lines
            if 'check_citations' in line and ('passes' in line or 'passed' in line)
        ]
        assert gates, (
            'The record step does not say the report is finished when check_citations passes'
        )
