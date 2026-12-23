"""Pin the pip-squeak plugin agent to the tasteful-python skill it preloads."""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

from plugin.frontmatter import find_variable_paths, read_frontmatter

if TYPE_CHECKING:
    from plugin.frontmatter import Frontmatter
    from plugin.manifests import PluginInventory

REPOSITORY_ROOT = Path(__file__).parents[2]
SKILL_NAME = 'tasteful-python'
PLUGIN_ROOT_VARIABLE = 'CLAUDE_PLUGIN_ROOT'
SKILL_DIR_VARIABLE = 'CLAUDE_SKILL_DIR'


@dataclass(slots=True, kw_only=True, frozen=True)
class SettingCase:
    key: str
    expected: str


@pytest.mark.unit
class TestPipSqueakAgent:
    agent_path = ('agents', 'pip-squeak.md')
    setting_cases = st.sampled_from((
        SettingCase(key='name', expected='pip-squeak'),
        SettingCase(key='model', expected='sonnet'),
        SettingCase(key='effort', expected='medium'),
        SettingCase(key='isolation', expected='worktree'),
    ))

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

    @given(case=setting_cases)
    def test_setting_is_pinned(self, *, case: SettingCase) -> None:
        frontmatter = read_frontmatter(REPOSITORY_ROOT.joinpath(*self.agent_path))
        assert frontmatter.fields[case.key] == case.expected

    def test_agent_preloads_the_plugin_skill(
        self, frontmatter: Frontmatter, plugin_skill_name: str
    ) -> None:
        assert plugin_skill_name in frontmatter.lists['skills']

    def test_every_plugin_root_path_exists(self, agent_file: Path, repository_root: Path) -> None:
        referenced = find_variable_paths(agent_file, PLUGIN_ROOT_VARIABLE)
        assert referenced
        assert [path for path in referenced if not repository_root.joinpath(path).exists()] == []


@pytest.mark.unit
class TestTastefulPythonSkill:
    skill_directory = ('skills', 'agents', SKILL_NAME)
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

    def test_skill_activates_on_python_files(self, skill_frontmatter: Frontmatter) -> None:
        assert '**/*.py' in skill_frontmatter.lists['paths']

    def test_listing_text_fits_the_skill_listing_cap(self, skill_frontmatter: Frontmatter) -> None:
        listing = skill_frontmatter.fields['description'] + skill_frontmatter.fields['when_to_use']
        assert len(listing) <= self.listing_cap

    def test_every_skill_dir_path_exists(self, skill_file: Path, skill_root: Path) -> None:
        referenced = find_variable_paths(skill_file, SKILL_DIR_VARIABLE)
        assert referenced
        assert [path for path in referenced if not skill_root.joinpath(path).exists()] == []
