"""Pin the python-worker plugin agent to the python-design skill it preloads."""

from typing import TYPE_CHECKING

import pytest

from plugin.frontmatter import find_variable_paths, read_frontmatter

if TYPE_CHECKING:
    from pathlib import Path

    from plugin.conftest import PluginInventory
    from plugin.frontmatter import Frontmatter

SKILL_NAME = 'python-design'
PLUGIN_ROOT_VARIABLE = 'CLAUDE_PLUGIN_ROOT'
SKILL_DIR_VARIABLE = 'CLAUDE_SKILL_DIR'


def python_worker_setting_cases() -> pytest.MarkDecorator:
    return pytest.mark.parametrize(
        ('key', 'expected'),
        [
            pytest.param('name', 'python-worker', id='name'),
            pytest.param('model', 'sonnet', id='model'),
            pytest.param('effort', 'medium', id='effort'),
        ],
    )


@pytest.mark.unit
class TestPythonWorkerAgent:
    agent_path = ('agents', 'python-worker.md')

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

    @python_worker_setting_cases()
    def test_setting_is_pinned(self, frontmatter: Frontmatter, key: str, expected: str) -> None:
        assert frontmatter.fields[key] == expected

    def test_agent_preloads_the_plugin_skill(
        self, frontmatter: Frontmatter, plugin_skill_name: str
    ) -> None:
        assert frontmatter.lists['skills'] == (plugin_skill_name,)

    def test_every_plugin_root_path_exists(self, agent_file: Path, repository_root: Path) -> None:
        referenced = find_variable_paths(agent_file, PLUGIN_ROOT_VARIABLE)
        assert referenced
        assert [path for path in referenced if not repository_root.joinpath(path).exists()] == []


@pytest.mark.unit
class TestPythonDesignSkill:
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

    def test_skill_activates_on_python_files(self, skill_frontmatter: Frontmatter) -> None:
        assert '"**/*.py"' in skill_frontmatter.lists['paths']

    def test_listing_text_fits_the_skill_listing_cap(self, skill_frontmatter: Frontmatter) -> None:
        listing = skill_frontmatter.fields['description'] + skill_frontmatter.fields['when_to_use']
        assert len(listing) <= self.listing_cap

    def test_every_skill_dir_path_exists(self, skill_file: Path, skill_root: Path) -> None:
        referenced = find_variable_paths(skill_file, SKILL_DIR_VARIABLE)
        assert referenced
        assert [path for path in referenced if not skill_root.joinpath(path).exists()] == []
