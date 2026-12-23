"""Top-level symbol kinds, modules too deep to walk, and star imports in symbol lookup."""

from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest
from python_agent_tools_core.services.project_root import ProjectRoot
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_facts_mcp.schemas.calls import Reference
from python_facts_mcp.schemas.sources import UnreadableSource
from python_facts_mcp.services.calls.references import find_symbol_usages
from python_facts_mcp.services.calls.symbols import select_targets
from python_facts_mcp.services.imports import load_project_index
from python_facts_mcp.services.parsing.sources import TOO_DEEP_MESSAGE

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from python_facts_mcp.schemas.calls import TargetedProject

DEEP_DEPTH = 3000
KINDS = MappingProxyType({
    'pkg/kinds.py': """\
LIMIT = 3
type Pair = tuple[int, int]


def build() -> None: ...


class Store: ...
""",
    'pkg/__init__.py': '',
})
DEEP = MappingProxyType({
    'pkg/__init__.py': '',
    'pkg/deep.py': 'value = ' + '.'.join(['a'] * DEEP_DEPTH) + '\n',
    'pkg/flat.py': 'def shallow() -> None: ...\n',
})
STAR = MappingProxyType({
    'pkg/__init__.py': '',
    'pkg/disk.py': 'def load() -> None: ...\n',
    'pkg/app.py': 'from pkg.disk import *\n\nload()\n',
    'pkg/direct.py': 'from pkg.disk import load\n\nload()\n',
})


def build_project(
    root: Path, files: Mapping[str, str], target_paths: tuple[str, ...]
) -> TargetedProject:
    builder = ProjectBuilder(root=root)
    for relative, text in files.items():
        builder.write(relative, text)

    index = load_project_index(ProjectRoot(path=root))
    return select_targets(index, frozenset(target_paths))


class TestTopLevelSymbols:
    @pytest.fixture
    def kinds_project(self, tmp_path: Path) -> TargetedProject:
        return build_project(tmp_path, KINDS, ('pkg/kinds.py',))

    @pytest.fixture
    def deep_project(self, tmp_path: Path) -> TargetedProject:
        return build_project(tmp_path, DEEP, ('pkg/deep.py', 'pkg/flat.py'))

    @pytest.fixture
    def star_project(self, tmp_path: Path) -> TargetedProject:
        return build_project(tmp_path, STAR, ('pkg/disk.py',))

    def test_functions_classes_and_constants_are_listed_with_their_kind(
        self, kinds_project: TargetedProject
    ) -> None:
        kinds = {item.name: item.kind for item in kinds_project.definitions}

        assert kinds == {
            'LIMIT': 'constant',
            'Pair': 'constant',
            'build': 'function',
            'Store': 'class',
        }

    def test_module_too_deep_to_walk_is_unreadable_and_others_are_mapped(
        self, deep_project: TargetedProject
    ) -> None:
        unreadable = UnreadableSource(path='pkg/deep.py', line=None, reason=TOO_DEEP_MESSAGE)

        assert deep_project.unreadable == (unreadable,)
        assert 'pkg.flat' in deep_project.scopes
        assert [item.name for item in deep_project.definitions] == ['shallow']

    def test_star_import_gives_no_symbol_use_of_its_own(
        self, star_project: TargetedProject
    ) -> None:
        [usage] = find_symbol_usages(star_project, 'pkg.disk.load')

        imported, called = usage.references

        assert imported == Reference(path='pkg/direct.py', line=1, context='import')
        assert called == Reference(path='pkg/direct.py', line=3, context='call')
