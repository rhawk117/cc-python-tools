import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from pydantic import ValidationError
from python_docs_mcp.core.exception import CapacityError
from python_docs_mcp.schemas.settings import Settings


def first_error(failure: pytest.ExceptionInfo[ValidationError]) -> object:
    return failure.value.errors()[0]['ctx']['error']


@pytest.fixture
def seven_suggestions_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('PYTHON_DOCS_SUGGESTION_COUNT', '7')


@pytest.fixture
def moved_window_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('PYTHON_DOCS_COMPLETION_FLOOR_VERSION', '3.12')
    monkeypatch.setenv('PYTHON_DOCS_COMPLETION_CEILING_VERSION', '3.20')


@pytest.fixture
def wordy_suggestion_count_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('PYTHON_DOCS_SUGGESTION_COUNT', 'many')


class TestDefaults:
    def test_source_defaults_apply_without_environment(self) -> None:
        settings = Settings()
        assert settings.cache_ttl_seconds == 24 * 60 * 60
        assert settings.inventory_cache_versions == 8
        assert settings.page_cache_bytes == 32 * 1024**2
        assert settings.section_cache_characters == 16 * 1024**2
        assert settings.missing_version_ttl_seconds == 5 * 60
        assert settings.download_max_bytes == 8 * 1024**2
        assert settings.inventory_max_bytes == 16 * 1024**2
        assert settings.call_timeout_seconds == 45

    def test_completion_window_defaults(self) -> None:
        settings = Settings()
        assert settings.completion_floor_version == '3.10'
        assert settings.completion_ceiling_version == '3.15'


class TestEnvironment:
    @pytest.mark.usefixtures('seven_suggestions_in_environment')
    def test_environment_overrides_a_setting(self) -> None:
        assert Settings().suggestion_count == 7

    @pytest.mark.usefixtures('moved_window_in_environment')
    def test_environment_moves_the_window(self) -> None:
        settings = Settings()
        assert settings.completion_floor_version == '3.12'
        assert settings.completion_ceiling_version == '3.20'

    @pytest.mark.usefixtures('wordy_suggestion_count_in_environment')
    def test_invalid_environment_value_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Settings()


class TestValidation:
    malformed_window_ends = st.sampled_from(('4.1', '3.x', 'latest', '3.', '2.7'))

    def test_broken_capacity_rule_raises_capacity_error(self) -> None:
        with pytest.raises(ValidationError) as failure:
            Settings(download_max_bytes=1, download_chunk_bytes=2)
        assert isinstance(first_error(failure), CapacityError)

    @given(text=malformed_window_ends)
    @example(text='4.1').via('next-major')
    @example(text='3.x').via('wildcard-minor')
    @example(text='latest').via('word')
    @example(text='3.').via('missing-minor')
    @example(text='2.7').via('previous-major')
    def test_malformed_window_end_is_rejected(self, *, text: str) -> None:
        with pytest.raises(ValidationError):
            Settings(completion_floor_version=text)
        with pytest.raises(ValidationError):
            Settings(completion_ceiling_version=text)

    def test_floor_above_ceiling_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Settings(completion_floor_version='3.14', completion_ceiling_version='3.9')

    def test_equal_ends_are_accepted(self) -> None:
        assert Settings(completion_floor_version='3.9', completion_ceiling_version='3.9')
