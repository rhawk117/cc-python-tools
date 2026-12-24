from typing import TYPE_CHECKING

import pytest
from test_harness.schemas.config import SuitePaths
from worker_orchestration.adapters.history import FixHistory
from worker_orchestration.services.findings.module_location import ModuleLocator
from worker_orchestration.services.suites.suite_map import SuiteMap
from worker_orchestration.testing.suite_runs import (
    SOURCE_FILE,
    TEST_FILE,
    create_suite_audit_harness,
)

if TYPE_CHECKING:
    from pathlib import Path

    from test_harness.testing.repositories import SampleRepository


@pytest.fixture
def shop(tmp_path: Path) -> SampleRepository:
    return create_suite_audit_harness(tmp_path.joinpath('repo')).sample


class TestSuiteMap:
    def map_test(self, shop: SampleRepository, source: str) -> frozenset[str]:
        shop.write_files({TEST_FILE: source})
        test_paths = frozenset({TEST_FILE})
        tracked_paths = frozenset(entry.path for entry in shop.repository.index)
        suite_map = SuiteMap(
            root=shop.root,
            test_paths=test_paths,
            module_locator=ModuleLocator(tracked_paths=tracked_paths, test_paths=test_paths),
        )
        return suite_map.list_modules(TEST_FILE)

    def test_a_direct_import_covers_its_module(self, shop: SampleRepository) -> None:
        assert self.map_test(shop, 'from shop.codec import encode_order\n') == {SOURCE_FILE}

    def test_a_package_import_covers_the_module_that_defines_the_name(
        self, shop: SampleRepository
    ) -> None:
        assert self.map_test(shop, 'from shop import encode_order\n') == {SOURCE_FILE}

    def test_an_import_from_elsewhere_covers_nothing(self, shop: SampleRepository) -> None:
        assert not self.map_test(shop, 'import json\n')


class TestFixHistory:
    def test_only_fix_commits_are_read(self, shop: SampleRepository) -> None:
        shop.commit_files('feat: more tests', {TEST_FILE: 'def test_new():\n    assert True\n'})
        history = FixHistory(repository=shop.repository, test_globs=SuitePaths())
        assert {fixed.subject for fixed in history.list_fixed_files()} == {
            'fix: keep colons in a sku'
        }
