import pytest
from worker_orchestration.services.findings.module_location import ModuleLocator

TRACKED_PATHS = frozenset({
    'src/pkg/a.py',
    'src/pkg/b.py',
    'src/other/pkg/b.py',
    'tests/unit/test_a.py',
})


class TestModuleLocator:
    @pytest.fixture
    def locator(self) -> ModuleLocator:
        return ModuleLocator(tracked_paths=TRACKED_PATHS, test_paths=frozenset())

    def test_an_import_resolves_to_its_tracked_module(self, locator: ModuleLocator) -> None:
        module = locator.locate_module('from pkg.a import read_upload\n')
        assert module == 'src/pkg/a.py'

    def test_an_ambiguous_import_resolves_to_nothing(self, locator: ModuleLocator) -> None:
        assert locator.locate_module('import pkg.b\n') is None

    def test_a_test_that_does_not_parse_resolves_to_nothing(self, locator: ModuleLocator) -> None:
        assert locator.locate_module('def test_broken(:\n') is None
