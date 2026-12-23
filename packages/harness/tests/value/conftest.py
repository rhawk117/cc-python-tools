import sys

import pytest
from test_harness.schemas.config import MutationSettings


@pytest.fixture(scope='session')
def interpreter_pytest() -> MutationSettings:
    return MutationSettings(command=(sys.executable, '-m', 'pytest'), timeout_seconds=120)
