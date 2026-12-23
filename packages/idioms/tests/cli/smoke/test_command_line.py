import io
from dataclasses import dataclass
from pathlib import Path

import pytest
from python_idioms.adapters.console import StandardIO
from python_idioms.cli import main

PLUGIN_ROOT = Path(__file__).resolve().parents[5]


@dataclass(slots=True, kw_only=True, frozen=True)
class CapturedStreams:
    stdout: io.StringIO
    stderr: io.StringIO

    @property
    def streams(self) -> StandardIO:
        return StandardIO(stdout=self.stdout, stderr=self.stderr)


@pytest.fixture
def captured() -> CapturedStreams:
    return CapturedStreams(stdout=io.StringIO(), stderr=io.StringIO())


class TestIdiomCheck:
    @pytest.fixture
    def hand_rolled_source(self, tmp_path: Path) -> Path:
        source_path = tmp_path.joinpath('sample.py')
        source_path.write_text('last = parts[len(parts) - 1]\n', encoding='utf-8')
        return source_path

    @pytest.fixture
    def clean_source(self, tmp_path: Path) -> Path:
        source_path = tmp_path.joinpath('sample.py')
        source_path.write_text('last = parts[-1]\n', encoding='utf-8')
        return source_path

    def test_the_catalog_verifies_against_the_plugin(self, captured: CapturedStreams) -> None:
        arguments = ['--plugin-root', str(PLUGIN_ROOT), 'verify']
        assert main(arguments, streams=captured.streams) == 0

    def test_a_hand_rolled_last_item_is_reported(
        self, hand_rolled_source: Path, captured: CapturedStreams
    ) -> None:
        exit_code = main(['check', str(hand_rolled_source)], streams=captured.streams)
        assert exit_code == 1
        assert 'length-minus-one-index' in captured.stdout.getvalue()

    def test_a_clean_file_exits_zero(self, clean_source: Path, captured: CapturedStreams) -> None:
        assert main(['check', str(clean_source)], streams=captured.streams) == 0


class TestCustomCatalog:
    misplaced_patterns = (
        'rules: [{name: sample, category: text, intent: a, write: b, patterns: ["f()"]}]\n'
    )

    @pytest.fixture
    def rules_path(self, tmp_path: Path) -> Path:
        rules_path = tmp_path.joinpath('idioms.yaml')
        rules_path.write_text(self.misplaced_patterns, encoding='utf-8')
        return rules_path

    def test_patterns_outside_match_are_refused(
        self, rules_path: Path, captured: CapturedStreams
    ) -> None:
        exit_code = main(['--rules', str(rules_path), 'table'], streams=captured.streams)
        assert exit_code == 2
        assert 'patterns' in captured.stderr.getvalue()

    def assert_unreadable_rules_refused(self, rules_path: Path, captured: CapturedStreams) -> None:
        exit_code = main(['--rules', str(rules_path), 'table'], streams=captured.streams)
        error_text = captured.stderr.getvalue()
        assert exit_code == 2
        assert str(rules_path) in error_text
        assert len(error_text.splitlines()) == 1
        assert 'Traceback' not in error_text

    @pytest.mark.regression
    def test_a_missing_rules_file_is_refused(
        self, tmp_path: Path, captured: CapturedStreams
    ) -> None:
        self.assert_unreadable_rules_refused(tmp_path.joinpath('absent.yaml'), captured)

    @pytest.mark.regression
    def test_a_folder_given_as_rules_is_refused(
        self, tmp_path: Path, captured: CapturedStreams
    ) -> None:
        self.assert_unreadable_rules_refused(tmp_path, captured)
