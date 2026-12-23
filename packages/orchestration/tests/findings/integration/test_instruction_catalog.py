from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.services.findings.instructions import InstructionCatalog

if TYPE_CHECKING:
    from pathlib import Path

SCANNED_PATHS = ('src/shop/cart.py', 'src/shop/api/routes.py', 'tests/test_cart.py')
ROUTES_FOLDER_FILES = ('CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md', '.claude/CLAUDE.md')
TEST_RULE_FRONTMATTER = (
    'paths:\n  - "tests/**/*.py"\n',
    'paths: "tests/**/*.py, docs/**/*.md"\n',
    'paths: test_*.py\n',
    'paths: /tests/*.py\n',
)


def map_instructions(root: Path, files: dict[str, str]) -> dict[str, set[str]]:
    for relative_path, text in files.items():
        root.joinpath(relative_path).parent.mkdir(parents=True, exist_ok=True)
        root.joinpath(relative_path).write_text(text)

    governed = InstructionCatalog(root=root).map_governed_paths(SCANNED_PATHS)
    return {path: set(paths) for path, paths in governed.items()}


class TestClaudeInstructions:
    @given(name=st.sampled_from(ROUTES_FOLDER_FILES))
    def test_a_root_instruction_file_governs_every_file(
        self, tmp_path_factory: pytest.TempPathFactory, *, name: str
    ) -> None:
        root = tmp_path_factory.mktemp('repo')
        assert map_instructions(root, {name: 'Use uv.\n'}) == {name: set(SCANNED_PATHS)}

    @given(name=st.sampled_from(ROUTES_FOLDER_FILES))
    def test_a_nested_instruction_file_governs_its_folder(
        self, tmp_path_factory: pytest.TempPathFactory, *, name: str
    ) -> None:
        root = tmp_path_factory.mktemp('repo')
        nested_name = f'src/shop/api/{name}'
        governed = map_instructions(root, {nested_name: 'Thin routes.\n'})
        assert governed == {nested_name: {'src/shop/api/routes.py'}}


class TestClaudeRules:
    @given(frontmatter=st.sampled_from(('', '---\npaths: [unclosed\n---\n')))
    @example(frontmatter='').via('no frontmatter')
    def test_a_rule_without_readable_paths_governs_every_file(
        self, tmp_path_factory: pytest.TempPathFactory, *, frontmatter: str
    ) -> None:
        root = tmp_path_factory.mktemp('repo')
        rule_text = f'{frontmatter}Be terse.\n'
        governed = map_instructions(root, {'.claude/rules/style.md': rule_text})
        assert governed == {'.claude/rules/style.md': set(SCANNED_PATHS)}

    @given(frontmatter=st.sampled_from(TEST_RULE_FRONTMATTER))
    @example(frontmatter='paths: test_*.py\n').via('no slash matches at any depth')
    @example(frontmatter='paths: /tests/*.py\n').via('leading slash anchors')
    def test_a_rule_governs_the_files_its_paths_match(
        self, tmp_path_factory: pytest.TempPathFactory, *, frontmatter: str
    ) -> None:
        root = tmp_path_factory.mktemp('repo')
        rule_text = f'---\n{frontmatter}---\nOne assert per claim.\n'
        governed = map_instructions(root, {'.claude/rules/testing/pytest.md': rule_text})
        assert governed == {'.claude/rules/testing/pytest.md': {'tests/test_cart.py'}}

    def test_a_nested_rule_matches_paths_from_its_own_folder(self, tmp_path: Path) -> None:
        rule_text = '---\npaths: "api/*.py"\n---\nThin routes.\n'
        rule_path = 'src/shop/.claude/rules/api.md'
        governed = map_instructions(tmp_path, {rule_path: rule_text})
        assert governed == {rule_path: {'src/shop/api/routes.py'}}

    def test_braces_expand_into_each_option(self, tmp_path: Path) -> None:
        rule_text = '---\npaths: "src/**/{cart,routes}.py"\n---\nNo globals.\n'
        governed = map_instructions(tmp_path, {'.claude/rules/source.md': rule_text})
        assert governed == {
            '.claude/rules/source.md': {'src/shop/cart.py', 'src/shop/api/routes.py'}
        }


class TestCopilotInstructions:
    @given(frontmatter=st.sampled_from(('', '---\napplyTo: [unclosed\n---\n')))
    @example(frontmatter='').via('no applyTo')
    def test_a_scoped_file_without_readable_globs_governs_nothing(
        self, tmp_path_factory: pytest.TempPathFactory, *, frontmatter: str
    ) -> None:
        root = tmp_path_factory.mktemp('repo')
        instruction_text = f'{frontmatter}Verb plus object.\n'
        instruction_path = '.github/instructions/python.instructions.md'
        assert map_instructions(root, {instruction_path: instruction_text}) == {}


class TestRepeatedInstructionPaths:
    scanned_paths = ('src/a.py', '.claude/hooks/h.py')

    @pytest.fixture
    def claude_folder_root(self, tmp_path: Path) -> Path:
        tmp_path.joinpath('.claude').mkdir()
        tmp_path.joinpath('.claude', 'CLAUDE.md').write_text('Use uv.\n')
        return tmp_path

    def test_a_file_under_the_claude_folder_keeps_the_root_file_for_the_rest(
        self, claude_folder_root: Path
    ) -> None:
        catalog = InstructionCatalog(root=claude_folder_root)
        governed = catalog.map_governed_paths(self.scanned_paths)
        assert set(governed['.claude/CLAUDE.md']) == set(self.scanned_paths)
