from typing import TYPE_CHECKING

import pytest
from python_agent_tools_core.services.project import PROJECT_ROOT_VARIABLE, PYPROJECT_NAME

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def undecodable_environment(tmp_path: Path) -> dict[str, str]:
    tmp_path.joinpath(PYPROJECT_NAME).write_bytes(b'[project]\nname = "\xff\xfe"\n')
    return {PROJECT_ROOT_VARIABLE: str(tmp_path)}
