"""Pin the plugin's skills and agents to the commands, agents and files they name."""

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Self, get_args

import pytest
import yaml
from python_docs_mcp.app import server as docs_server
from python_facts_mcp.app import server as facts_server
from worker_orchestration.schemas.plans import AgentName

from plugin.frontmatter import find_variable_paths, read_frontmatter

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

COMPONENT_REFERENCE = re.compile(r'\bpython-agent-tools:([a-z][a-z-]*)')
ALLOWED_COMMAND = re.compile(r'Bash\(([\w-]+)')
LISTING_CAP = 1_536
RUN_SETTINGS = frozenset({'model', 'effort', 'maxTurns'})
MCP_TOOL_PREFIX = 'mcp__plugin_python-agent-tools_'
DOCS_TOOL_PREFIX = f'{MCP_TOOL_PREFIX}python-docs-mcp__'
FACTS_TOOL_PREFIX = f'{MCP_TOOL_PREFIX}python-facts-mcp__'
TOOL_SKILLS = MappingProxyType({
    'collect_python_facts': 'python-agent-tools:python-facts',
    'map_python_calls': 'python-agent-tools:python-facts',
    'check_citations': 'python-agent-tools:check-citations',
})


async def list_served_tools() -> set[str]:
    servers = (('python-docs-mcp', docs_server), ('python-facts-mcp', facts_server))
    return {
        f'{MCP_TOOL_PREFIX}{name}__{tool.name}'
        for name, server in servers
        for tool in await server.list_tools()
    }


def find_mcp_tools(agent_file: Path) -> set[str]:
    tool_names = read_frontmatter(agent_file).tool_names
    return {name for name in tool_names if name.startswith('mcp__')}


def find_unloaded_tool_skills(agent_file: Path) -> set[str]:
    frontmatter = read_frontmatter(agent_file)
    needed = {TOOL_SKILLS[name] for name in frontmatter.select_mcp_tools(FACTS_TOOL_PREFIX)}
    return needed - set(frontmatter.lists.get('skills', ()))


def find_missing_paths(document: Path, variable: str, folder: Path) -> set[str]:
    referenced = find_variable_paths(document, variable)
    return {path for path in referenced if not folder.joinpath(path).exists()}


def find_allowed_commands(skill_file: Path) -> set[str]:
    allowed_tools = read_frontmatter(skill_file).lists['allowed-tools']
    return {name for tool in allowed_tools for name in ALLOWED_COMMAND.findall(tool)}


def is_model_only(skill_file: Path) -> bool:
    fields = read_frontmatter(skill_file).fields
    switches = (fields.get('user-invocable'), fields.get('disable-model-invocation'))
    return switches == ('false', 'false')


def measure_listing(skill_file: Path) -> int:
    _, frontmatter, _ = skill_file.read_text('utf-8').split('---\n', 2)
    fields = yaml.safe_load(frontmatter)
    return len(fields['description'] + fields.get('when_to_use', ''))


@dataclass(slots=True, kw_only=True, frozen=True)
class ShippedComponents:
    root: Path
    agent_files: tuple[Path, ...]
    skill_files: tuple[Path, ...]

    @classmethod
    def read(cls, root: Path) -> Self:
        return cls(
            root=root,
            agent_files=tuple(sorted(root.glob('agents/*.md'))),
            skill_files=tuple(sorted(root.glob('skills/**/SKILL.md'))),
        )

    @property
    def documents(self) -> tuple[Path, ...]:
        return (*self.agent_files, *sorted(self.root.glob('skills/**/*.md')))

    @property
    def agent_names(self) -> set[str]:
        return {path.stem for path in self.agent_files}

    @property
    def skill_names(self) -> set[str]:
        return {path.parent.name for path in self.skill_files}

    @property
    def command_names(self) -> set[str]:
        return {path.name for path in self.root.glob('bin/*')}

    def name_documents(self, documents: Iterable[Path]) -> set[str]:
        return {document.relative_to(self.root).as_posix() for document in documents}


@pytest.fixture
def shipped(repository_root: Path) -> ShippedComponents:
    return ShippedComponents.read(repository_root)


@pytest.mark.unit
class TestShippedAgents:
    def test_every_agent_sets_its_model_effort_and_turn_limit(
        self, shipped: ShippedComponents
    ) -> None:
        unset = {
            path
            for path in shipped.agent_files
            if RUN_SETTINGS - read_frontmatter(path).fields.keys()
        }
        assert shipped.name_documents(unset) == set()

    def test_only_peptalk_holds_the_docs_tools(self, shipped: ShippedComponents) -> None:
        holders = {
            path.stem
            for path in shipped.agent_files
            if read_frontmatter(path).select_mcp_tools(DOCS_TOOL_PREFIX)
        }
        assert holders == {'peptalk'}

    def test_every_agent_preloads_the_skill_of_each_facts_tool(
        self, shipped: ShippedComponents
    ) -> None:
        unloaded = {path for path in shipped.agent_files if find_unloaded_tool_skills(path)}
        assert shipped.name_documents(unloaded) == set()

    async def test_every_agent_mcp_tool_is_served(self, shipped: ShippedComponents) -> None:
        listed = set().union(*map(find_mcp_tools, shipped.agent_files))
        assert listed - await list_served_tools() == set()


@pytest.mark.unit
class TestShippedComponents:
    def test_each_agent_is_named_after_its_file(self, shipped: ShippedComponents) -> None:
        declared = {read_frontmatter(path).fields['name'] for path in shipped.agent_files}
        assert declared == shipped.agent_names

    def test_each_skill_is_named_after_its_folder(self, shipped: ShippedComponents) -> None:
        declared = {read_frontmatter(path).fields['name'] for path in shipped.skill_files}
        assert declared == shipped.skill_names

    def test_only_agent_skills_are_hidden_from_users(self, shipped: ShippedComponents) -> None:
        hidden = {path for path in shipped.skill_files if is_model_only(path)}
        assert hidden == set(shipped.root.glob('skills/agents/*/SKILL.md'))

    def test_every_named_component_ships(self, shipped: ShippedComponents) -> None:
        texts = (document.read_text('utf-8') for document in shipped.documents)
        named = {name for text in texts for name in COMPONENT_REFERENCE.findall(text)}
        assert named - shipped.agent_names - shipped.skill_names == set()

    def test_every_allowed_command_ships(self, shipped: ShippedComponents) -> None:
        allowed = set().union(*map(find_allowed_commands, shipped.skill_files))
        assert allowed - shipped.command_names == {'uv'}

    def test_every_plan_agent_ships(self, shipped: ShippedComponents) -> None:
        assert set(get_args(AgentName.__value__)) - shipped.agent_names == set()

    def test_every_plugin_root_path_exists(self, shipped: ShippedComponents) -> None:
        missing = {
            document
            for document in shipped.documents
            if find_missing_paths(document, 'CLAUDE_PLUGIN_ROOT', shipped.root)
        }
        assert shipped.name_documents(missing) == set()

    def test_every_skill_directory_path_exists(self, shipped: ShippedComponents) -> None:
        missing = {
            skill_file
            for skill_file in shipped.skill_files
            if find_missing_paths(skill_file, 'CLAUDE_SKILL_DIR', skill_file.parent)
        }
        assert shipped.name_documents(missing) == set()

    def test_every_listing_fits_the_skill_listing_cap(self, shipped: ShippedComponents) -> None:
        oversized = {path for path in shipped.skill_files if measure_listing(path) > LISTING_CAP}
        assert shipped.name_documents(oversized) == set()
