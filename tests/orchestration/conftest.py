from typing import TYPE_CHECKING

import pytest
from worker_orchestration.workspace.repository import GitWorkspace

from tests.harness.support.repositories import SampleRepository

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def sample(tmp_path: Path) -> SampleRepository:
    repository = SampleRepository.create(tmp_path.joinpath('repo'))
    repository.commit_files(
        'initial import',
        {
            'src/demo/__init__.py': '',
            'src/demo/urls.py': ('def take_last(parts):\n    return parts[len(parts) - 1]\n'),
            'tests/unit/demo/test_urls.py': (
                'import pytest\n\nfrom demo.urls import take_last\n\n\n'
                "@pytest.mark.parametrize('parts', [['a'], ['a', 'b']])\n"
                'def test_take_last(parts):\n    assert take_last(parts) == parts[-1]\n'
            ),
            '.github/instructions/python.instructions.md': (
                '---\napplyTo: "src/**/*.py"\n---\nFunctions are verb plus object.\n'
            ),
            'src/demo/AGENTS.md': 'Keep the demo small.\n',
        },
    )
    return repository


@pytest.fixture
def workspace(sample: SampleRepository) -> GitWorkspace:
    discovered = GitWorkspace.discover(sample.root.joinpath('src'))
    assert isinstance(discovered, GitWorkspace)
    return discovered
