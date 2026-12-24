"""Which source modules each test file covers, read from its imports.

A test that imports from a package also covers the modules the package's `__init__.py`
imports from, because the names it tests are defined there. Only modules that define a
function or a class count: the others hold nothing to plant a fault in.
"""

import ast
from dataclasses import dataclass
from itertools import chain
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from worker_orchestration.services.suites.examples import SuiteModuleSurvey
from worker_orchestration.services.suites.triage import has_definitions

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

    from worker_orchestration.services.findings.module_location import ModuleLocator

PACKAGE_FILE = '__init__.py'


def iter_module_files(folder: PurePosixPath, dotted: str) -> Iterator[str]:
    target = folder.joinpath(*filter(None, dotted.split('.')))
    yield from (f'{target}.py', target.joinpath(PACKAGE_FILE).as_posix())


def iter_relative_imports(package_file: str, tree: ast.Module) -> Iterator[str]:
    package = PurePosixPath(package_file).parent
    imports = (node for node in tree.body if isinstance(node, ast.ImportFrom) and node.level)
    for node in imports:
        folder = chain([package], package.parents)
        base = next((path for depth, path in enumerate(folder, 1) if depth == node.level), package)
        module = node.module or ''
        yield from iter_module_files(base, module)
        for alias in node.names:
            yield from iter_module_files(base, f'{module}.{alias.name}')


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteMap:
    root: Path
    test_paths: frozenset[str]
    module_locator: ModuleLocator

    def read_source(self, path: str) -> str:
        source_file = self.root.joinpath(path)
        return source_file.read_text('utf-8') if source_file.is_file() else ''

    def list_reexported(self, module: str) -> frozenset[str]:
        if PurePosixPath(module).name != PACKAGE_FILE:
            return frozenset()

        source = self.read_source(module)
        survey = SuiteModuleSurvey.parse(source, module)
        if survey is None:
            return frozenset()

        relative = self.module_locator.tracked_paths.intersection(
            iter_relative_imports(module, survey.tree)
        )
        return relative.union(self.module_locator.locate_modules(source))

    def is_measurable(self, module: str) -> bool:
        survey = SuiteModuleSurvey.parse(self.read_source(module), module)
        return survey is not None and has_definitions(survey)

    def list_modules(self, test_path: str) -> frozenset[str]:
        imported = self.module_locator.locate_modules(self.read_source(test_path))
        reexported = map(self.list_reexported, imported)
        return frozenset(filter(self.is_measurable, imported.union(*reexported)))

    def map_modules(self) -> dict[str, frozenset[str]]:
        return {path: self.list_modules(path) for path in sorted(self.test_paths)}


def list_importers(modules_by_test: dict[str, frozenset[str]], module: str) -> tuple[str, ...]:
    return tuple(path for path, modules in modules_by_test.items() if module in modules)


def collect_modules(
    modules_by_test: dict[str, frozenset[str]], test_paths: Iterable[str]
) -> frozenset[str]:
    return frozenset(
        chain.from_iterable(modules_by_test.get(path, frozenset()) for path in test_paths)
    )
