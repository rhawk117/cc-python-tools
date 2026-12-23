from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.core.exception import InvalidConfigError
from test_harness.schemas.config import ProjectConfig, load_project_config

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def configured_root(tmp_path: Path) -> Path:
    tmp_path.joinpath('.property-tests.yaml').write_text(
        'tiers: [unit]\nmutation:\n  hypothesis_profile: dev\n', encoding='utf-8'
    )
    return tmp_path


class TestLoadProjectConfig:
    unknown_keys = st.from_regex(r'x[a-z_]{0,10}', fullmatch=True)
    rejected_documents = st.sampled_from((
        'tiers: [unit\n',
        'mutation:\n  command: []\n',
        'tiers: 3\n',
        ': :\n',
    ))

    def load_document(
        self, tmp_path_factory: pytest.TempPathFactory, document: str
    ) -> ProjectConfig | InvalidConfigError:
        root = tmp_path_factory.mktemp('config')
        root.joinpath('.property-tests.yaml').write_text(document, encoding='utf-8')
        return load_project_config(root)

    def test_missing_file_gives_defaults(self, tmp_path: Path) -> None:
        assert load_project_config(tmp_path) == ProjectConfig()

    @given(key=unknown_keys)
    def test_unknown_key_is_reported_not_raised(
        self, tmp_path_factory: pytest.TempPathFactory, *, key: str
    ) -> None:
        loaded = self.load_document(tmp_path_factory, f'{key}: 1\n')
        assert isinstance(loaded, InvalidConfigError)

    @given(document=rejected_documents)
    @example(document='mutation:\n  command: []\n').via('empty test command')
    def test_malformed_or_invalid_documents_are_reported_not_raised(
        self, tmp_path_factory: pytest.TempPathFactory, *, document: str
    ) -> None:
        loaded = self.load_document(tmp_path_factory, document)
        assert isinstance(loaded, InvalidConfigError)

    def test_settings_are_read(self, configured_root: Path) -> None:
        config = load_project_config(configured_root)
        assert isinstance(config, ProjectConfig)
        assert config.mutation.hypothesis_profile == 'dev'
        assert set(config.tiers) == {'unit'}
