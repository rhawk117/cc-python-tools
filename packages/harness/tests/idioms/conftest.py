import pytest
from test_harness.services.idioms.catalog import RuleCatalog


@pytest.fixture(scope='session')
def rule_catalog() -> RuleCatalog:
    return RuleCatalog.bundled()
