"""Integration tests for the .gitignore walk, with git itself as the oracle."""

from os import environ
from typing import TYPE_CHECKING

import anyio
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.services.gitignore import ProjectWalker
from python_agent_tools_core.testing.projects import ProjectBuilder

if TYPE_CHECKING:
    from pathlib import Path

type IgnoreFiles = dict[str, list[str]]


async def run_git(root: Path, *arguments: str) -> str:
    environment = {'PATH': environ['PATH'], 'GIT_CONFIG_NOSYSTEM': '1'}
    done = await anyio.run_process(('git', *arguments), cwd=root, env=environment)
    return done.stdout.decode()


def list_walked(walker: ProjectWalker, start: Path) -> set[str]:
    found = (path.relative_to(walker.root) for path in walker.iter_files(start))
    return {path.as_posix() for path in found if '.git' not in path.parts}


class TestAgreementWithGit:
    files = (
        'a',
        'a.py',
        '#b',
        'b/a',
        'b/a.py',
        'b/c/a.py',
        'b/c/b',
        'c/a/b.py',
        'c/b/a/a.py',
        'c/b/c',
        'c/x y',
        'c/x ',
        '.d/a.py',
    )
    segments = st.sampled_from((
        'a',
        'b',
        'c',
        'a.py',
        '*.py',
        '*',
        '**',
        '?',
        '[ab]',
        '[!a]',
        '[^a]',
        'a*',
        '.*',
        r'\a',
        'x ',
    ))
    patterns = st.builds(
        '{}{}{}{}'.format,
        st.sampled_from(('', '!')),
        st.sampled_from(('', '/')),
        st.lists(segments, min_size=1, max_size=3).map('/'.join),
        st.sampled_from(('', '/', ' ')),
    )
    ignore_files = st.dictionaries(
        st.sampled_from(('.gitignore', 'b/.gitignore', 'c/b/.gitignore')),
        st.lists(patterns, max_size=5),
        max_size=3,
    )

    async def create_repository(self, root: Path, ignore_files: IgnoreFiles) -> None:
        project = ProjectBuilder(root=root)
        for relative in self.files:
            project.write(relative)

        for relative, lines in ignore_files.items():
            project.write(relative, '\n'.join(lines))

        await run_git(root, 'init', '--quiet')

    @given(ignore_files=ignore_files)
    @example(ignore_files={'.gitignore': ['b/', '!b/a.py']}).via('child of an ignored folder')
    @example(ignore_files={'.gitignore': ['*.py'], 'b/.gitignore': ['!a.py']}).via('deeper wins')
    @example(ignore_files={'.gitignore': ['b/**', '!b/c/']}).via('contents pattern')
    @example(ignore_files={'.gitignore': ['# a', '', r'\#b', r'x\ ']}).via('comments and escapes')
    @example(ignore_files={'.gitignore': ['a.py\r', 'b/\r']}).via('carriage return')
    @example(ignore_files={'.gitignore': ['\N{ZERO WIDTH NO-BREAK SPACE}a.py']}).via(
        'byte order mark'
    )
    async def test_walk_finds_the_files_git_does_not_ignore(
        self, tmp_path_factory: pytest.TempPathFactory, *, ignore_files: IgnoreFiles
    ) -> None:
        root = tmp_path_factory.mktemp('repository')
        await self.create_repository(root, ignore_files)
        listed = await run_git(root, 'ls-files', '--others', '--exclude-standard', '-z')

        walked = list_walked(ProjectWalker(root=root, default_patterns=()), root)

        assert walked == set(filter(None, listed.split('\0')))


class TestRulesAboveTheStart:
    ignoring_patterns = st.sampled_from((
        'generated/',
        'generated/*',
        'generated/**',
        '/generated',
        '*',
    ))

    @pytest.fixture
    def repository(self, tmp_path: Path) -> ProjectBuilder:
        repository = ProjectBuilder(root=tmp_path.joinpath('repository'))
        repository.write('.git/HEAD')
        repository.write('.gitignore', 'generated/\n')
        repository.write('member/src/a.py')
        repository.write('member/src/generated/b.py')
        return repository

    @pytest.fixture
    def rules_outside_the_repository(self, tmp_path: Path) -> None:
        ProjectBuilder(root=tmp_path).write('.gitignore', '*.py\n')

    def create_ignoring_project(self, root: Path, pattern: str) -> ProjectBuilder:
        project = ProjectBuilder(root=root)
        project.write('.gitignore', f'{pattern}\n')
        project.write('generated/pkg/b.py')
        return project

    def test_repository_rules_reach_a_member_project(self, repository: ProjectBuilder) -> None:
        walker = ProjectWalker(root=repository.root.joinpath('member'))

        assert list_walked(walker, walker.root) == {'src/a.py'}

    @pytest.mark.usefixtures('rules_outside_the_repository')
    def test_rules_outside_the_repository_are_not_read(self, repository: ProjectBuilder) -> None:
        walker = ProjectWalker(root=repository.root)

        assert list_walked(walker, walker.root) == {'.gitignore', 'member/src/a.py'}

    @given(pattern=ignoring_patterns)
    def test_ignored_folder_named_as_the_start_is_walked(
        self, tmp_path_factory: pytest.TempPathFactory, *, pattern: str
    ) -> None:
        project = self.create_ignoring_project(tmp_path_factory.mktemp('project'), pattern)
        walker = ProjectWalker(root=project.root)

        found = list_walked(walker, project.root.joinpath('generated/pkg'))

        assert found == {'generated/pkg/b.py'}

    def test_rules_above_a_start_that_is_not_ignored_still_apply(
        self, repository: ProjectBuilder
    ) -> None:
        walker = ProjectWalker(root=repository.root)

        found = list_walked(walker, repository.root.joinpath('member/src'))

        assert found == {'member/src/a.py'}


class TestDefaultPatterns:
    @pytest.fixture
    def project(self, tmp_path: Path) -> ProjectBuilder:
        project = ProjectBuilder(root=tmp_path.joinpath('project'))
        project.write('a.py')
        project.write('.github/b.py')
        project.write('__pycache__/c.py')
        return project

    @pytest.fixture
    def restoring_project(self, project: ProjectBuilder) -> ProjectBuilder:
        project.write('.gitignore', '!.github/\n')
        return project

    def test_hidden_folders_and_bytecode_are_skipped(self, project: ProjectBuilder) -> None:
        assert list_walked(ProjectWalker(root=project.root), project.root) == {'a.py'}

    def test_project_can_bring_a_default_back(self, restoring_project: ProjectBuilder) -> None:
        walker = ProjectWalker(root=restoring_project.root)

        found = list_walked(walker, walker.root)

        assert found == {'.gitignore', 'a.py', '.github/b.py'}
