import pytest
from python_docs_mcp.lifespan import get_config_registry
from python_docs_mcp.testing.clock import FakeClock
from python_docs_mcp.testing.server import ServerHarness


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def harness() -> ServerHarness:
    return ServerHarness(registry=get_config_registry())
