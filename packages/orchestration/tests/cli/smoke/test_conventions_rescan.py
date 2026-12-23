import io
from collections import Counter
from contextlib import redirect_stderr
from operator import attrgetter
from typing import TYPE_CHECKING

import msgspec
import pygit2
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.cli.conventions import main
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.testing.command_runs import ConventionsHarness

if TYPE_CHECKING:
    from pathlib import Path

LAST_ITEM_SOURCE = 'def take_last(parts):\n    return parts[len(parts) - 1]\n'
CHOICES = ('project', 'plugin', 'plugin-where-silent')


def create_project(root: Path, *modules: str) -> ConventionsHarness:
    sample = SampleRepository.create(root.joinpath('repo'))
    files = {f'src/demo/{module}.py': LAST_ITEM_SOURCE for module in modules}
    sample.commit_files('initial import', files)
    return ConventionsHarness(root=sample.root)


def judge_project(project: ConventionsHarness, reason: str) -> None:
    project.run_command('scan')
    project.run_command('leave', '1', f'--reason={reason}')
    location = ('--path', 'src/demo/urls.py', '--line', '1')
    project.run_command(
        'add', *location, '--rule', 'naming', '--message', 'judged', '--source', 'review'
    )


class TestRescan:
    reasons = st.text(st.characters(categories=('L', 'N', 'Zs')), min_size=1, max_size=30)

    @pytest.fixture
    def judged(self, tmp_path: Path) -> ConventionsHarness:
        project = create_project(tmp_path, 'urls')
        judge_project(project, 'kept on purpose')
        return project

    @given(added_lines=st.integers(min_value=1, max_value=30), reason=reasons)
    def test_a_rescan_keeps_judgments_on_moved_findings(
        self, tmp_path_factory: pytest.TempPathFactory, *, added_lines: int, reason: str
    ) -> None:
        project = create_project(tmp_path_factory.mktemp('rescan'), 'urls')
        judge_project(project, reason)
        set_aside, review = project.read_record().findings
        source_path = project.root.joinpath('src/demo/urls.py')
        source_path.write_text('\n' * added_lines + LAST_ITEM_SOURCE, encoding='utf-8')
        project.run_command('scan')
        judgments = {
            (finding.number, finding.source, finding.line, finding.verdict, finding.reason)
            for finding in project.read_record().findings
        }
        assert judgments == {
            (1, 'python-idioms', set_aside.line + added_lines, 'leave', reason),
            (2, 'review', review.line, 'open', ''),
        }

    def test_fresh_forgets_judgments_and_numbers_from_one(self, judged: ConventionsHarness) -> None:
        judged.run_command('scan', '--fresh')
        [finding] = judged.read_record().findings
        judgment = {'number': finding.number, 'verdict': finding.verdict, 'source': finding.source}
        assert judgment == {'number': 1, 'verdict': 'open', 'source': 'python-idioms'}

    @given(choices=st.permutations(CHOICES))
    def test_another_conventions_choice_is_refused_without_a_write(
        self, tmp_path_factory: pytest.TempPathFactory, *, choices: list[str]
    ) -> None:
        recorded, requested, _ = choices
        project = create_project(tmp_path_factory.mktemp('choice'), 'urls')
        project.run_command('scan', '--conventions', recorded)
        saved = project.record_path.read_bytes()
        result = project.run_command('scan', '--conventions', requested)
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert '--fresh' in result.error
        assert project.record_path.read_bytes() == saved

    @given(content=st.binary(max_size=40).map(b'!'.__add__))
    @example(content=b'').via('empty file')
    @example(content=b'{}').via('missing fields')
    def test_an_unreadable_record_stays_until_fresh_replaces_it(
        self, tmp_path_factory: pytest.TempPathFactory, *, content: bytes
    ) -> None:
        project = create_project(tmp_path_factory.mktemp('unreadable'), 'urls')
        project.record_path.parent.mkdir()
        project.record_path.write_bytes(content)
        refused = project.run_command('scan')
        assert refused.exit_code == ExitCode.CANNOT_RUN
        assert project.record_path.read_bytes() == content
        project.run_command('scan', '--fresh')
        assert project.read_record().numbers == {1}


class TestScanOutput:
    @pytest.fixture
    def scanned(self, tmp_path: Path) -> ConventionsHarness:
        project = create_project(tmp_path, 'urls', 'paths')
        project.run_command('scan')
        return project

    def test_markdown_counts_what_the_merge_did(self, scanned: ConventionsHarness) -> None:
        scanned.root.joinpath('src/demo/paths.py').unlink()
        result = scanned.run_command('scan')
        assert 'Kept: 1. Added: 0. Dropped: 1.' in result.output.splitlines()

    def test_json_output_is_the_saved_record(self, scanned: ConventionsHarness) -> None:
        result = scanned.run_command('scan', '--format', 'json')
        assert msgspec.json.decode(result.output, type=FindingsRecord) == scanned.read_record()


class TestFilesPerSlice:
    module_names = st.sets(st.sampled_from(('urls', 'paths', 'names', 'sizes')), min_size=2)

    @given(modules=module_names)
    def test_a_limit_of_one_gives_each_file_its_own_slice(
        self, tmp_path_factory: pytest.TempPathFactory, *, modules: set[str]
    ) -> None:
        project = create_project(tmp_path_factory.mktemp('slices'), *modules)
        project.run_command('scan')
        project.run_command('plan', '--pick', 'all', '--files-per-slice', '1')
        slice_files = map(attrgetter('files'), project.read_plan().slices)
        expected = Counter((f'src/demo/{module}.py',) for module in modules)
        assert Counter(map(tuple, slice_files)) == expected

    @given(limit=st.integers(max_value=0))
    @example(limit=0).via('one below the minimum')
    def test_a_limit_below_one_is_refused(self, *, limit: int) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr), pytest.raises(SystemExit) as raised:
            main(['plan', '--pick', 'all', f'--files-per-slice={limit}'])

        assert raised.value.code == ExitCode.CANNOT_RUN
        assert f'{limit} is below 1' in stderr.getvalue()


class TestVerifyRecords:
    module_names = ('urls', 'paths', 'names')

    @given(fixed=st.sets(st.sampled_from(module_names), min_size=1))
    def test_fixed_findings_are_saved_and_counted_the_same_again(
        self, tmp_path_factory: pytest.TempPathFactory, *, fixed: set[str]
    ) -> None:
        project = create_project(tmp_path_factory.mktemp('verify'), *self.module_names)
        project.run_command('scan')
        project.run_command('plan', '--pick', 'all')
        for module in fixed:
            source_path = project.root.joinpath(f'src/demo/{module}.py')
            source_path.write_text('def take_last(parts):\n    return parts[-1]\n', 'utf-8')

        first = project.run_command('verify')
        verdicts = {item.path: item.verdict for item in project.read_record().findings}
        second = project.run_command('verify')
        assert verdicts == {
            f'src/demo/{module}.py': 'fixed' if module in fixed else 'open'
            for module in self.module_names
        }
        assert f'Fixed: {len(fixed)}.' in first.output
        assert second.output == first.output


class TestBaseScan:
    new_names = st.sets(st.text(st.sampled_from('abc'), min_size=1, max_size=4), min_size=1)
    unknown_names = st.text(st.sampled_from('xyz'), min_size=1, max_size=8)

    @given(names=new_names)
    def test_a_file_committed_since_the_base_is_covered(
        self, tmp_path_factory: pytest.TempPathFactory, *, names: set[str]
    ) -> None:
        sample = SampleRepository.create(tmp_path_factory.mktemp('base').joinpath('repo'))
        base = sample.commit_files('initial import', {'src/demo/urls.py': LAST_ITEM_SOURCE})
        added = {f'src/demo/extra_{name}.py': LAST_ITEM_SOURCE for name in names}
        sample.commit_files('add modules', added)
        project = ConventionsHarness(root=sample.root)
        project.run_command('scan', '--base', base)
        record = project.read_record()
        assert set(record.scope) == set(added)
        assert {item.path for item in record.findings} == set(added)

    @given(base=unknown_names)
    @example(base='0' * 40).via('an id the repository does not hold')
    @example(base=str(pygit2.hash(LAST_ITEM_SOURCE.encode()))).via('a file, not a commit')
    def test_a_base_that_is_no_commit_is_refused_without_a_record(
        self, tmp_path_factory: pytest.TempPathFactory, *, base: str
    ) -> None:
        project = create_project(tmp_path_factory.mktemp('no-base'), 'urls')
        result = project.run_command('scan', f'--base={base}')
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert not project.record_path.exists()
