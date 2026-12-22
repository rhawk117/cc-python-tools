"""Pin the reader and reviewer agents to their tools and to the facts server's tool names."""

import re
from typing import TYPE_CHECKING

import pytest
from python_facts_mcp.app import server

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
    plan_step = '## 9. Plan and build'
    done_step = '## Done when'
    entry_step = '## Enter at build'
    counted = 'count every reference to a line of code in the report, in whatever form you wrote it'
    comparison = 'compare that count with `checked`'
    covered = 'and `checked` is not smaller than your count'

    @pytest.fixture
    def skill_lines(self, repository_root: Path) -> list[str]:
        skill = repository_root.joinpath('skills', 'review-python', 'SKILL.md')
        return skill.read_text('utf-8').splitlines()

    @pytest.fixture
    def record_step_lines(self, skill_lines: list[str]) -> list[str]:
        start = skill_lines.index(self.record_step)
        return skill_lines[start : skill_lines.index(self.choice_step)]

    @pytest.fixture
    def record_step_sentences(self, record_step_lines: list[str]) -> list[str]:
        return re.split(r'(?<=\.)\s+', '\n'.join(record_step_lines))

    @pytest.fixture
    def plan_step_text(self, skill_lines: list[str]) -> str:
        start = skill_lines.index(self.plan_step)
        return '\n'.join(skill_lines[start : skill_lines.index(self.done_step)])

    @pytest.fixture
    def entry_plan_keys(self, repository_root: Path) -> frozenset[str]:
        recipe = repository_root.joinpath('skills', 'implement', 'references', 'recipe.md')
        entry = recipe.read_text('utf-8').partition(self.entry_step)[2].partition('\n### ')[0]
        return frozenset(re.findall(r'^- `(\w+)`', entry, re.MULTILINE))

    def test_plan_step_names_every_key_the_recipe_requires(
        self, plan_step_text: str, entry_plan_keys: frozenset[str]
    ) -> None:
        assert entry_plan_keys, 'The recipe lists no plan key under its entry step'
        missing = {key for key in entry_plan_keys if f'`{key}' not in plan_step_text}
        assert missing == set()

    def test_report_counts_every_reference_to_a_line_of_code(
        self, record_step_sentences: list[str]
    ) -> None:
        counting = [line for line in record_step_sentences if self.comparison in line]
        assert counting, 'The record step does not compare the citation count with `checked`'
        complete = {sentence for sentence in counting if self.counted in sentence}
        assert complete, (
            'The citation count does not cover every reference in whatever form it was written'
        )
        narrowed = {sentence for sentence in counting if 'path.py' in sentence}
        assert narrowed == set(), 'The citation count is narrowed to one written form'

    def test_report_is_finished_only_when_every_citation_was_checked(
        self, record_step_sentences: list[str]
    ) -> None:
        finish = [line for line in record_step_sentences if 'finished only when' in line]
        assert finish, 'The record step does not say when the report is finished'
        compared = {sentence for sentence in finish if self.covered in sentence}
        assert compared, (
            'The report can be finished without comparing `checked` with the citation count'
        )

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
