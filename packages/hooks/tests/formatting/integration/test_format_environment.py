"""Which files the format hook leaves alone, and which ruff it starts."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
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
    from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class BrokenRuff:
    content: str
    mode: int


class TestFormatScope:
    excluded_names = st.sampled_from((
        'generated/module.py',
        'generated/nested/module.py',
        'node_modules/module.py',
        'skipped.py',
    ))
    excluding_project = (
        f'{UV_RUFF_PROJECT}[tool.ruff]\nextend-exclude = ["generated", "skipped.py"]\n'
    )

    @settings(deadline=None)
    @given(name=excluded_names)
    def test_file_ruff_excludes_is_left_untouched(
        self, tmp_path_factory: pytest.TempPathFactory, *, name: str
    ) -> None:
        project = create_project(tmp_path_factory, self.excluding_project)
        assert project.format_new_source(name) == LEFT_UNTOUCHED

    def test_file_outside_the_project_is_left_untouched(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        source = tmp_path_factory.mktemp('outside').joinpath('module.py')
        source.write_text(UNFORMATTED, encoding='utf-8')
        assert project.format_source(source) == LEFT_UNTOUCHED

    def test_link_out_of_the_project_is_left_untouched(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        outside = tmp_path_factory.mktemp('outside').joinpath('module.py')
        outside.write_text(UNFORMATTED, encoding='utf-8')
        link = project.root.joinpath('linked.py')
        link.symlink_to(outside)
        assert project.format_source(link) == LEFT_UNTOUCHED


class TestProjectEnvironment:
    broken_executables = st.sampled_from((
        BrokenRuff(content='#!/bin/sh\nexit 2\n', mode=0o644),
        BrokenRuff(content='#!/missing/interpreter\n', mode=0o755),
        BrokenRuff(content='not a program\n', mode=0o755),
    ))

    def assert_formatted_without_changing_environment(
        self, project: HookProject, root: Path
    ) -> None:
        __tracebackhide__ = True
        source = project.write_source('module.py')
        before = snapshot_environment(root)
        project.run_hook(source)
        assert source.read_text(encoding='utf-8') == FORMATTED
        assert snapshot_environment(root) == before

    def test_project_without_environment_gets_none(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        project = create_bare_project(tmp_path_factory, UV_RUFF_PROJECT)
        assert project.format_new_source('module.py') == LEFT_UNTOUCHED
        assert not snapshot_environment(project.root)

    def test_environment_without_ruff_is_left_alone(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        project = create_bare_project(tmp_path_factory, UV_RUFF_PROJECT)
        create_environment(project.root.joinpath('.venv'))
        source = project.write_source('module.py')
        before = snapshot_environment(project.root)
        assert project.format_source(source) == LEFT_UNTOUCHED
        assert snapshot_environment(project.root) == before

    @settings(deadline=None)
    @given(broken=broken_executables)
    def test_ruff_that_cannot_be_executed_is_left_alone(
        self, tmp_path_factory: pytest.TempPathFactory, *, broken: BrokenRuff
    ) -> None:
        project = create_bare_project(tmp_path_factory, UV_RUFF_PROJECT)
        install_ruff_stand_in(project.root, broken.content, broken.mode)
        assert project.format_new_source('module.py') == LEFT_UNTOUCHED

    def test_formatting_writes_no_lock_file(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        self.assert_formatted_without_changing_environment(project, project.root)

    def test_environment_without_interpreter_links_stays_as_it_was(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        project.root.joinpath('uv.lock').write_text('version = 1\n', encoding='utf-8')
        for link in project.root.joinpath('.venv', 'bin').glob('python*'):
            link.unlink()

        self.assert_formatted_without_changing_environment(project, project.root)

    def test_nested_project_uses_the_parent_environment(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        parent = create_project(tmp_path_factory, '')
        member = HookProject(root=parent.root.joinpath('member'))
        member.root.mkdir()
        member.root.joinpath('pyproject.toml').write_text(
            f'[project]\nname = "member"\nversion = "1"\n\n{UV_RUFF_PROJECT}', encoding='utf-8'
        )
        self.assert_formatted_without_changing_environment(member, parent.root)

    def test_configured_environment_is_used(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        project = create_bare_project(tmp_path_factory, UV_RUFF_PROJECT)
        install_ruff(create_environment(project.root.joinpath('tools')))
        source = project.write_source('module.py')
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv('UV_PROJECT_ENVIRONMENT', 'tools')
            project.run_hook(source)

        assert source.read_text(encoding='utf-8') == FORMATTED
        assert not snapshot_environment(project.root)
