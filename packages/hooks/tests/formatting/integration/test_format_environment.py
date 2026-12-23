"""Which files the format hook leaves alone, and which ruff it starts."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_hooks.testing.projects import (
    FORMATTED,
    LEFT_UNTOUCHED,
    UNFORMATTED,
    UV_RUFF_PROJECT,
    HookProject,
    create_bare_project,
    create_environment,
    create_project,
    install_ruff,
    install_ruff_stand_in,
    snapshot_environment,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

EXCLUDING_PROJECT = f'{UV_RUFF_PROJECT}[tool.ruff]\nextend-exclude = ["generated", "skipped.py"]\n'


@dataclass(slots=True, kw_only=True, frozen=True)
class BrokenRuff:
    content: str
    mode: int


@pytest.fixture(scope='module')
def excluding_project(tmp_path_factory: pytest.TempPathFactory) -> HookProject:
    return create_project(tmp_path_factory, EXCLUDING_PROJECT)


def create_broken_ruff_project(factory: pytest.TempPathFactory, broken: BrokenRuff) -> HookProject:
    project = create_bare_project(factory, UV_RUFF_PROJECT)
    install_ruff_stand_in(project.root, broken.content, broken.mode)
    return project


@pytest.fixture
def bare_project(tmp_path_factory: pytest.TempPathFactory) -> HookProject:
    return create_bare_project(tmp_path_factory, UV_RUFF_PROJECT)


@pytest.fixture
def project_without_ruff(bare_project: HookProject) -> HookProject:
    create_environment(bare_project.root.joinpath('.venv'))
    return bare_project


@pytest.fixture
def project(tmp_path_factory: pytest.TempPathFactory) -> HookProject:
    return create_project(tmp_path_factory, UV_RUFF_PROJECT)


@pytest.fixture
def project_without_interpreter_links(project: HookProject) -> HookProject:
    project.root.joinpath('uv.lock').write_text('version = 1\n', encoding='utf-8')
    for link in project.root.joinpath('.venv', 'bin').glob('python*'):
        link.unlink()

    return project


@pytest.fixture
def parent_project(tmp_path_factory: pytest.TempPathFactory) -> HookProject:
    return create_project(tmp_path_factory, '')


@pytest.fixture
def member_project(parent_project: HookProject) -> HookProject:
    member = HookProject(root=parent_project.root.joinpath('member'))
    member.root.mkdir()
    member.root.joinpath('pyproject.toml').write_text(
        f'[project]\nname = "member"\nversion = "1"\n\n{UV_RUFF_PROJECT}', encoding='utf-8'
    )
    return member


@pytest.fixture
def tools_environment_project(bare_project: HookProject) -> Iterator[HookProject]:
    install_ruff(create_environment(bare_project.root.joinpath('tools')))
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('UV_PROJECT_ENVIRONMENT', 'tools')
        yield bare_project


class TestFormatScope:
    excluded_names = st.sampled_from((
        'generated/module.py',
        'generated/nested/module.py',
        'node_modules/module.py',
        'skipped.py',
    ))

    @pytest.fixture
    def outside_source(self, tmp_path_factory: pytest.TempPathFactory) -> Path:
        source = tmp_path_factory.mktemp('outside').joinpath('module.py')
        source.write_text(UNFORMATTED, encoding='utf-8')
        return source

    @pytest.fixture
    def linked_source(self, project: HookProject, outside_source: Path) -> Path:
        link = project.root.joinpath('linked.py')
        link.symlink_to(outside_source)
        return link

    @given(name=excluded_names)
    def test_file_ruff_excludes_is_left_untouched(
        self, excluding_project: HookProject, *, name: str
    ) -> None:
        assert excluding_project.format_new_source(name) == LEFT_UNTOUCHED

    def test_file_outside_the_project_is_left_untouched(
        self, project: HookProject, outside_source: Path
    ) -> None:
        assert project.format_source(outside_source) == LEFT_UNTOUCHED

    def test_link_out_of_the_project_is_left_untouched(
        self, project: HookProject, linked_source: Path
    ) -> None:
        assert project.format_source(linked_source) == LEFT_UNTOUCHED


class TestProjectEnvironment:
    broken_executables = st.sampled_from((
        BrokenRuff(content='#!/bin/sh\nexit 2\n', mode=0o644),
        BrokenRuff(content='#!/missing/interpreter\n', mode=0o755),
        BrokenRuff(content='not a program\n', mode=0o755),
    ))

    def assert_formatted_without_changing_environment(
        self, project: HookProject, root: Path
    ) -> None:
        source = project.write_source('module.py')
        before = snapshot_environment(root)
        project.run_hook(source)
        assert source.read_text(encoding='utf-8') == FORMATTED
        assert snapshot_environment(root) == before

    def test_project_without_environment_gets_none(self, bare_project: HookProject) -> None:
        assert bare_project.format_new_source('module.py') == LEFT_UNTOUCHED
        assert not snapshot_environment(bare_project.root)

    def test_environment_without_ruff_is_left_alone(
        self, project_without_ruff: HookProject
    ) -> None:
        source = project_without_ruff.write_source('module.py')
        before = snapshot_environment(project_without_ruff.root)
        assert project_without_ruff.format_source(source) == LEFT_UNTOUCHED
        assert snapshot_environment(project_without_ruff.root) == before

    @given(broken=broken_executables)
    def test_ruff_that_cannot_be_executed_is_left_alone(
        self, tmp_path_factory: pytest.TempPathFactory, *, broken: BrokenRuff
    ) -> None:
        project = create_broken_ruff_project(tmp_path_factory, broken)
        assert project.format_new_source('module.py') == LEFT_UNTOUCHED

    def test_formatting_writes_no_lock_file(self, project: HookProject) -> None:
        self.assert_formatted_without_changing_environment(project, project.root)

    def test_environment_without_interpreter_links_stays_as_it_was(
        self, project_without_interpreter_links: HookProject
    ) -> None:
        self.assert_formatted_without_changing_environment(
            project_without_interpreter_links, project_without_interpreter_links.root
        )

    def test_nested_project_uses_the_parent_environment(
        self, parent_project: HookProject, member_project: HookProject
    ) -> None:
        self.assert_formatted_without_changing_environment(member_project, parent_project.root)

    def test_configured_environment_is_used(self, tools_environment_project: HookProject) -> None:
        source = tools_environment_project.write_source('module.py')
        tools_environment_project.run_hook(source)
        assert source.read_text(encoding='utf-8') == FORMATTED
        assert not snapshot_environment(tools_environment_project.root)
