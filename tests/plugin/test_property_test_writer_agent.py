"""Pin the property-test-writer agent to the pytest-hypothesis skill and the harness it runs."""

from typing import TYPE_CHECKING

import pytest
from test_harness.idioms.catalog import RuleCatalog

from plugin.frontmatter import find_variable_paths, read_frontmatter

if TYPE_CHECKING:
    from pathlib import Path

    from plugin.conftest import PluginInventory
    from plugin.frontmatter import Frontmatter

SKILL_NAME = 'pytest-hypothesis'
PLUGIN_ROOT_VARIABLE = 'CLAUDE_PLUGIN_ROOT'
SKILL_DIR_VARIABLE = 'CLAUDE_SKILL_DIR'
HARNESS_PACKAGE = '--package test-harness test-harness'


@pytest.mark.unit
class TestPropertyTestWriterAgent:
    agent_path = ('agents', 'property-test-writer.md')
    pinned_settings = (('name', 'property-test-writer'), ('model', 'haiku'), ('effort', 'high'))

    @pytest.fixture
    def agent_file(self, repository_root: Path) -> Path:
        return repository_root.joinpath(*self.agent_path)

    @pytest.fixture
    def frontmatter(self, agent_file: Path) -> Frontmatter:
        return read_frontmatter(agent_file)

    @pytest.fixture
    def plugin_skill_name(self, claude_plugin: PluginInventory) -> str:
        plugin_name = claude_plugin.manifest.required_key('name')
        return f'{plugin_name}:{SKILL_NAME}'

    def test_settings_are_pinned(self, frontmatter: Frontmatter) -> None:
        assert set(self.pinned_settings) - frontmatter.fields.items() == set()

    def test_agent_preloads_the_plugin_skill(
        self, frontmatter: Frontmatter, plugin_skill_name: str
    ) -> None:
        assert frontmatter.lists['skills'] == (plugin_skill_name,)

    def test_every_plugin_root_path_exists(self, agent_file: Path, repository_root: Path) -> None:
        referenced = find_variable_paths(agent_file, PLUGIN_ROOT_VARIABLE)
        assert referenced
        assert {path for path in referenced if not repository_root.joinpath(path).exists()} == set()

    def test_agent_runs_the_workspace_harness(self, agent_file: Path) -> None:
        assert HARNESS_PACKAGE in agent_file.read_text('utf-8')


@pytest.mark.unit
class TestPytestHypothesisSkill:
    skill_directory = ('skills', SKILL_NAME)
    listing_cap = 1_536

    @pytest.fixture
    def skill_root(self, repository_root: Path) -> Path:
        return repository_root.joinpath(*self.skill_directory)

    @pytest.fixture
    def skill_file(self, skill_root: Path) -> Path:
        return skill_root.joinpath('SKILL.md')

    @pytest.fixture
    def skill_frontmatter(self, skill_file: Path) -> Frontmatter:
        return read_frontmatter(skill_file)

    def test_skill_ships_under_the_name_the_agent_preloads(
        self, skill_frontmatter: Frontmatter
    ) -> None:
        assert skill_frontmatter.fields['name'] == SKILL_NAME

    def test_skill_can_be_preloaded_into_a_subagent(self, skill_frontmatter: Frontmatter) -> None:
        assert skill_frontmatter.fields['disable-model-invocation'] == 'false'

    def test_skill_activates_on_conftest_files(self, skill_frontmatter: Frontmatter) -> None:
        paths = {path.strip('"\'') for path in skill_frontmatter.lists['paths']}
        assert '**/conftest.py' in paths

    def test_allowed_command_runs_the_workspace_harness(
        self, skill_frontmatter: Frontmatter
    ) -> None:
        commands = skill_frontmatter.lists['allowed-tools']
        assert {command for command in commands if HARNESS_PACKAGE not in command} == set()

    def test_listing_text_fits_the_skill_listing_cap(self, skill_frontmatter: Frontmatter) -> None:
        listing = skill_frontmatter.fields['description'] + skill_frontmatter.fields['when_to_use']
        assert len(listing) <= self.listing_cap

    def test_every_skill_dir_path_exists(self, skill_file: Path, skill_root: Path) -> None:
        referenced = find_variable_paths(skill_file, SKILL_DIR_VARIABLE)
        assert referenced
        assert {path for path in referenced if not skill_root.joinpath(path).exists()} == set()


@pytest.mark.unit
class TestRuleReference:
    reference_path = ('skills', SKILL_NAME, 'references', 'rules.md')

    @pytest.fixture
    def rule_reference(self, repository_root: Path) -> str:
        return repository_root.joinpath(*self.reference_path).read_text('utf-8')

    def test_reference_matches_the_bundled_rules(self, rule_reference: str) -> None:
        assert rule_reference == f'{RuleCatalog.bundled().render_markdown()}\n'
