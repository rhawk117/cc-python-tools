"""Which tracked module a test file's imports point at.

A test resolves to a module only when exactly one tracked non-test module matches its
imports; a test file that does not parse has no module to infer.
"""

import ast
from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

from test_harness.services.idioms.source import ImportMap

if TYPE_CHECKING:
    from collections.abc import Iterator


def iter_module_candidates(qualified_name: str) -> Iterator[str]:
    module_path = qualified_name.replace('.', '/')
    yield from (f'{module_path}.py', f'{module_path}/__init__.py')
    parent_path, _, _ = module_path.rpartition('/')
    if parent_path:
        yield from (f'{parent_path}.py', f'{parent_path}/__init__.py')


def matches_candidate(tracked_path: str, candidate: str) -> bool:
    return tracked_path == candidate or tracked_path.endswith(f'/{candidate}')


@dataclass(slots=True, kw_only=True, frozen=True)
class ModuleLocator:
    tracked_paths: frozenset[str]
    test_paths: frozenset[str]

    def find_tracked_modules(self, candidate: str) -> set[str]:
        return {
            tracked_path
            for tracked_path in self.tracked_paths.difference(self.test_paths)
            if matches_candidate(tracked_path, candidate)
        }

    def locate_modules(self, test_source: str) -> frozenset[str]:
        try:
            test_tree = ast.parse(test_source)
        except SyntaxError:
            return frozenset()

        import_map = ImportMap.read(test_tree)
        candidates = chain.from_iterable(map(iter_module_candidates, import_map.aliases.values()))
        return frozenset(chain.from_iterable(map(self.find_tracked_modules, candidates)))

    def locate_module(self, test_source: str) -> str | None:
        modules = self.locate_modules(test_source)
        if len(modules) != 1:
            return None

        [module] = modules
        return module
