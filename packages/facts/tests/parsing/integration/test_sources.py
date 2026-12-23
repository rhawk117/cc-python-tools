"""Integration tests for loading and parsing requested sources without running them."""

import io
import sys
import tarfile
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.services.project_root import ProjectRoot
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_facts_mcp.schemas.sources import ParsedModule, SourceFile, UnreadableSource
from python_facts_mcp.services.parsing.sources import load_sources, parse_source

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from python_facts_mcp.schemas.sources import LoadedSources


@dataclass(slots=True, kw_only=True, frozen=True)
class RangeCase:
    start: int
    end: int
    expected: tuple[str, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class EncodingCase:
    content: bytes


@dataclass(slots=True, kw_only=True, frozen=True)
class LineCountCase:
    text: str
    count: int


@pytest.fixture
def project(tmp_path: Path) -> ProjectBuilder:
    return ProjectBuilder(root=tmp_path.joinpath('project'))


def write_bytes(project: ProjectBuilder, relative: str, content: bytes) -> Path:
    target = project.root.joinpath(relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def create_project(
    tmp_path_factory: pytest.TempPathFactory, files: Mapping[str, bytes]
) -> ProjectBuilder:
    project = ProjectBuilder(root=tmp_path_factory.mktemp('project'))
    for relative, content in files.items():
        write_bytes(project, relative, content)
    return project


def extract_named_pipe(root: Path, relative: str) -> None:
    member = tarfile.TarInfo(relative)
    member.type = tarfile.FIFOTYPE
    content = io.BytesIO()
    with tarfile.open(fileobj=content, mode='w') as writer:
        writer.addfile(member)

    content.seek(0)
    with tarfile.open(fileobj=content) as reader:
        reader.extractall(root, filter='tar')


def unreadable_locations(loaded: LoadedSources) -> tuple[tuple[str, int | None], ...]:
    return tuple((item.path, item.line) for item in loaded.unreadable)


def parsed_paths(loaded: LoadedSources) -> tuple[str, ...]:
    return tuple(module.source.path for module in loaded.modules)


class TestParseSource:
    def test_valid_source_is_parsed(self) -> None:
        outcome = parse_source(SourceFile(path='module.py', text='value = 1\n'))

        assert isinstance(outcome, ParsedModule)

    def test_syntax_error_keeps_the_error_line(self) -> None:
        outcome = parse_source(SourceFile(path='module.py', text='ok = 1\ndef broken(:\n'))

        assert isinstance(outcome, UnreadableSource)
        assert outcome.path == 'module.py'
        assert outcome.line == 2


class TestSourceFile:
    SOURCE = SourceFile(path='module.py', text='first\nsecond\nthird\n')
    ranges = st.sampled_from((
        RangeCase(start=1, end=1, expected=('first',)),
        RangeCase(start=2, end=3, expected=('second', 'third')),
        RangeCase(start=3, end=9, expected=('third',)),
    ))
    line_count_files = st.sampled_from((
        LineCountCase(text='', count=0),
        LineCountCase(text='value = 1\n', count=1),
        LineCountCase(text='value = 1\n\n', count=2),
        LineCountCase(text='value = 1\x0c\nother = 2\n', count=2),
        LineCountCase(text='value = 1\r\nother = 2\r\n', count=2),
        LineCountCase(text='value = 1\rother = 2\r', count=2),
    ))

    @given(case=ranges)
    def test_line_range_is_one_based_and_inclusive(self, *, case: RangeCase) -> None:
        assert self.SOURCE.line_range(case.start, case.end) == case.expected

    @given(case=line_count_files)
    def test_line_count_matches_the_parser_line_numbers(
        self, tmp_path_factory: pytest.TempPathFactory, *, case: LineCountCase
    ) -> None:
        files = {'pkg/module.py': case.text.encode('utf-8')}
        project = create_project(tmp_path_factory, files)

        loaded = load_sources(ProjectRoot(path=project.root), ['pkg'])

        assert tuple(module.source.line_count for module in loaded.modules) == (case.count,)


class TestLoadSources:
    LATIN_SOURCE = '# -*- coding: latin-1 -*-\nname = "café"\n'.encode('latin-1')
    MARKER = 'ran.marker'
    undecodable_files = st.sampled_from((
        EncodingCase(content=b'name = "caf\xe9"\n'),
        EncodingCase(content=b'first = 1\nsecond = 2\nname = "caf\xe9"\n'),
        EncodingCase(content=b'# -*- coding: no-such-codec -*-\nvalue = 1\n'),
        EncodingCase(content=b'# -*- coding: ascii -*-\nname = "caf\xe9"\n'),
    ))

    broken_codec_files = st.sampled_from((
        EncodingCase(content=b'# coding: rot13\nvalue = 1\n'),
        EncodingCase(content=b'# coding: base64\nvalue = 1\n'),
        EncodingCase(content=b'# coding: undefined\nvalue = 1\n'),
        EncodingCase(content=b'# coding: utf-7\nname = "+2AA-"\n'),
        EncodingCase(content=b'# coding: unicode_escape\nname = "\\ud800"\n'),
    ))

    @pytest.fixture
    def mixed_project(self, project: ProjectBuilder) -> ProjectBuilder:
        project.write('pkg/good.py', 'value = 1\n')
        project.write('pkg/bad.py', 'def broken(:\n')
        write_bytes(project, 'pkg/latin.py', self.LATIN_SOURCE)
        write_bytes(project, 'pkg/raw.py', 'name = "café"\n'.encode('latin-1'))
        return project

    @pytest.fixture
    def project_with_deep_source(self, project: ProjectBuilder) -> ProjectBuilder:
        project.write('pkg/good.py', 'value = 1\n')
        project.write('pkg/deep.py', 'x = a' + '.b' * 100_000 + '\n')
        return project

    @pytest.fixture
    def latin_project(self, project: ProjectBuilder) -> ProjectBuilder:
        write_bytes(project, 'pkg/latin.py', self.LATIN_SOURCE)
        return project

    @pytest.fixture
    def project_with_effect(self, project: ProjectBuilder) -> ProjectBuilder:
        marker = project.root.joinpath(self.MARKER)
        project.write(
            'pkg/effect.py', f'from pathlib import Path\n\nPath({str(marker)!r}).touch()\n'
        )
        return project

    @pytest.mark.regression
    @given(case=broken_codec_files)
    def test_broken_codec_is_unreadable_and_others_are_parsed(
        self, tmp_path_factory: pytest.TempPathFactory, *, case: EncodingCase
    ) -> None:
        files = {'pkg/good.py': b'value = 1\n', 'pkg/broken.py': case.content}
        project = create_project(tmp_path_factory, files)

        loaded = load_sources(ProjectRoot(path=project.root), ['pkg'])

        assert parsed_paths(loaded) == ('pkg/good.py',)
        assert unreadable_locations(loaded) == (('pkg/broken.py', None),)

    def test_partitions_parsed_and_unreadable_files(self, mixed_project: ProjectBuilder) -> None:
        loaded = load_sources(ProjectRoot(path=mixed_project.root), ['pkg'])

        first_parsed, second_parsed = parsed_paths(loaded)
        first_unreadable, second_unreadable = (item.path for item in loaded.unreadable)
        assert first_parsed == 'pkg/good.py'
        assert second_parsed == 'pkg/latin.py'
        assert first_unreadable == 'pkg/bad.py'
        assert second_unreadable == 'pkg/raw.py'

    def test_source_nested_too_deeply_is_unreadable_and_others_are_parsed(
        self, project_with_deep_source: ProjectBuilder
    ) -> None:
        loaded = load_sources(ProjectRoot(path=project_with_deep_source.root), ['pkg'])

        unreadable = tuple((item.path, item.line, item.reason) for item in loaded.unreadable)
        assert parsed_paths(loaded) == ('pkg/good.py',)
        assert unreadable == (('pkg/deep.py', None, 'source is nested too deeply to parse'),)

    def test_honours_the_encoding_cookie(self, latin_project: ProjectBuilder) -> None:
        loaded = load_sources(ProjectRoot(path=latin_project.root), ['pkg/latin.py'])

        assert 'café' in loaded.modules[0].source.text

    @given(case=undecodable_files)
    def test_undecodable_file_is_unreadable_without_a_line(
        self, tmp_path_factory: pytest.TempPathFactory, *, case: EncodingCase
    ) -> None:
        project = create_project(tmp_path_factory, {'pkg/module.py': case.content})

        loaded = load_sources(ProjectRoot(path=project.root), ['pkg/module.py'])

        assert unreadable_locations(loaded) == (('pkg/module.py', None),)

    def test_top_level_code_is_not_run(self, project_with_effect: ProjectBuilder) -> None:
        marker = project_with_effect.root.joinpath(self.MARKER)

        loaded = load_sources(ProjectRoot(path=project_with_effect.root), ['pkg/effect.py'])

        assert not marker.exists()
        assert len(loaded.modules) == 1


class TestLoadRequestedPaths:
    @pytest.fixture
    def project_with_pipe(self, project: ProjectBuilder) -> ProjectBuilder:
        project.write('pkg/good.py', 'value = 1\n')
        extract_named_pipe(project.root, 'pkg/pipe.py')
        return project

    @pytest.fixture
    def project_with_dangling_link(self, project: ProjectBuilder) -> ProjectBuilder:
        project.write('pkg/__init__.py')
        link = project.root.joinpath('pkg/module.py')
        link.symlink_to(project.root.joinpath('pkg/missing.py'))
        return project

    @pytest.mark.skipif(sys.platform == 'win32', reason='named pipes need a POSIX filesystem')
    def test_path_that_is_no_file_or_folder_is_unreadable(
        self, project_with_pipe: ProjectBuilder
    ) -> None:
        root = ProjectRoot(path=project_with_pipe.root)

        loaded = load_sources(root, ['pkg/pipe.py', 'pkg/good.py'])

        assert parsed_paths(loaded) == ('pkg/good.py',)
        assert unreadable_locations(loaded) == (('pkg/pipe.py', None),)
        reasons = tuple(item.reason for item in loaded.unreadable)
        assert reasons == ('pkg/pipe.py is neither a file nor a folder',)

    def test_dangling_link_is_reported_as_unreadable(
        self, project_with_dangling_link: ProjectBuilder
    ) -> None:
        root = ProjectRoot(path=project_with_dangling_link.root)

        loaded = load_sources(root, ['pkg/module.py'])

        assert unreadable_locations(loaded) == (('pkg/module.py', None),)

    def test_missing_requested_path_is_reported_not_skipped(self, project: ProjectBuilder) -> None:
        loaded = load_sources(ProjectRoot(path=project.root), ['pkg/absent.py'])

        assert not loaded.modules
        assert unreadable_locations(loaded) == (('pkg/absent.py', None),)
