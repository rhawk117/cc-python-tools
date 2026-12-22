import io
from dataclasses import dataclass
from pathlib import Path

import pytest
from python_idioms.cli import StandardStreams, main

PLUGIN_ROOT = Path(__file__).resolve().parents[5]


@dataclass(slots=True, kw_only=True, frozen=True)
class CapturedStreams:
    stdout: io.StringIO
    stderr: io.StringIO

    @property
    def streams(self) -> StandardStreams:
        return StandardStreams(stdout=self.stdout, stderr=self.stderr)


@pytest.fixture
def captured() -> CapturedStreams:
    return CapturedStreams(stdout=io.StringIO(), stderr=io.StringIO())


class TestIdiomCheck:
    def test_the_catalog_verifies_against_the_plugin(self, captured: CapturedStreams) -> None:
        arguments = ['--plugin-root', str(PLUGIN_ROOT), 'verify']
        assert main(arguments, streams=captured.streams) == 0

    def test_a_hand_rolled_last_item_is_reported(
        self, tmp_path: Path, captured: CapturedStreams
    ) -> None:
        source_path = tmp_path.joinpath('sample.py')
        source_path.write_text('last = parts[len(parts) - 1]\n', encoding='utf-8')
        exit_code = main(['check', str(source_path)], streams=captured.streams)
        assert exit_code == 1
        assert 'length-minus-one-index' in captured.stdout.getvalue()

    def test_a_clean_file_exits_zero(self, tmp_path: Path, captured: CapturedStreams) -> None:
        source_path = tmp_path.joinpath('sample.py')
        source_path.write_text('last = parts[-1]\n', encoding='utf-8')
        assert main(['check', str(source_path)], streams=captured.streams) == 0


class TestCustomCatalog:
    misplaced_patterns = (
        'rules: [{name: sample, category: text, intent: a, write: b, patterns: ["f()"]}]\n'
    )

    def test_patterns_outside_match_are_refused(
        self, tmp_path: Path, captured: CapturedStreams
    ) -> None:
        rules_path = tmp_path.joinpath('idioms.yaml')
        rules_path.write_text(self.misplaced_patterns, encoding='utf-8')
        exit_code = main(['--rules', str(rules_path), 'table'], streams=captured.streams)
        assert exit_code == 2
        assert 'patterns' in captured.stderr.getvalue()
