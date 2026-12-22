"""Integration tests for loading and parsing requested sources without running them."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.parsing.sources import (
    ParsedModule,
    SourceFile,
    UnreadableSource,
    load_sources,
    parse_source,
)
from python_facts_mcp.project_root import ProjectRoot

from tests.facts.support.projects import ProjectBuilder

if TYPE_CHECKING:
    from pathlib import Path

    from python_facts_mcp.parsing.sources import (
        LoadedSources,
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class RangeCase:
    start: int
    end: int
    expected: tuple[str, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class EncodingCase:
    content: bytes


@pytest.fixture
def project(tmp_path: Path) -> ProjectBuilder:
    return ProjectBuilder(root=tmp_path / 'project')


def write_bytes(project: ProjectBuilder, relative: str, content: bytes) -> Path:
    target = project.root.joinpath(relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def unreadable_locations(loaded: LoadedSources) -> list[tuple[str, int | None]]:
    return [(item.path, item.line) for item in loaded.unreadable]


class TestParseSource:
    def test_valid_source_is_parsed(self) -> None:
        outcome = parse_source(SourceFile(path='module.py', text='value = 1\n'))

        assert isinstance(outcome, ParsedModule)

    def test_syntax_error_keeps_the_error_line(self) -> None:
        outcome = parse_source(SourceFile(path='module.py', text='ok = 1\ndef broken(:\n'))

        assert isinstance(outcome, UnreadableSource)
        assert (outcome.path, outcome.line) == ('module.py', 2)


class TestSourceFile:
    SOURCE = SourceFile(path='module.py', text='first\nsecond\nthird\n')
    ranges = st.sampled_from((
        RangeCase(start=1, end=1, expected=('first',)),
        RangeCase(start=2, end=3, expected=('second', 'third')),
        RangeCase(start=3, end=9, expected=('third',)),
    ))

    @given(case=ranges)
    def test_line_range_is_one_based_and_inclusive(self, *, case: RangeCase) -> None:
        assert self.SOURCE.line_range(case.start, case.end) == case.expected


class TestLoadSources:
    undecodable_files = st.sampled_from((
        EncodingCase(content=b'name = "caf\xe9"\n'),
        EncodingCase(content=b'first = 1\nsecond = 2\nname = "caf\xe9"\n'),
        EncodingCase(content=b'# -*- coding: no-such-codec -*-\nvalue = 1\n'),
        EncodingCase(content=b'# -*- coding: ascii -*-\nname = "caf\xe9"\n'),
    ))

    def test_partitions_parsed_and_unreadable_files(self, project: ProjectBuilder) -> None:
        project.write('pkg/good.py', 'value = 1\n')
        project.write('pkg/bad.py', 'def broken(:\n')
        write_bytes(
            project, 'pkg/latin.py', '# -*- coding: latin-1 -*-\nname = "café"\n'.encode('latin-1')
        )
        write_bytes(project, 'pkg/raw.py', 'name = "café"\n'.encode('latin-1'))

        loaded = load_sources(ProjectRoot(path=project.root), ['pkg'])

        parsed = tuple(module.source.path for module in loaded.modules)
        unreadable = tuple(item.path for item in loaded.unreadable)
        assert (parsed, unreadable) == (
            ('pkg/good.py', 'pkg/latin.py'),
            ('pkg/bad.py', 'pkg/raw.py'),
        )

    def test_honours_the_encoding_cookie(self, project: ProjectBuilder) -> None:
        write_bytes(
            project, 'pkg/latin.py', '# -*- coding: latin-1 -*-\nname = "café"\n'.encode('latin-1')
        )

        loaded = load_sources(ProjectRoot(path=project.root), ['pkg/latin.py'])

        assert 'café' in loaded.modules[0].source.text

    @given(case=undecodable_files)
    def test_undecodable_file_is_unreadable_without_a_line(
        self, tmp_path_factory: pytest.TempPathFactory, *, case: EncodingCase
    ) -> None:
        project = ProjectBuilder(root=tmp_path_factory.mktemp('project'))
        write_bytes(project, 'pkg/module.py', case.content)

        loaded = load_sources(ProjectRoot(path=project.root), ['pkg/module.py'])

        assert unreadable_locations(loaded) == [('pkg/module.py', None)]

    def test_dangling_link_is_reported_as_unreadable(self, project: ProjectBuilder) -> None:
        project.write('pkg/__init__.py')
        project.root.joinpath('pkg/module.py').symlink_to(project.root.joinpath('pkg/missing.py'))

        loaded = load_sources(ProjectRoot(path=project.root), ['pkg/module.py'])

        assert unreadable_locations(loaded) == [('pkg/module.py', None)]

    def test_missing_requested_path_is_reported_not_skipped(self, project: ProjectBuilder) -> None:
        loaded = load_sources(ProjectRoot(path=project.root), ['pkg/absent.py'])

        assert loaded.modules == ()
        assert unreadable_locations(loaded) == [('pkg/absent.py', None)]

    def test_top_level_code_is_not_run(self, project: ProjectBuilder) -> None:
        marker = project.root.joinpath('ran.marker')
        project.write(
            'pkg/effect.py', f'from pathlib import Path\n\nPath({str(marker)!r}).touch()\n'
        )

        loaded = load_sources(ProjectRoot(path=project.root), ['pkg/effect.py'])

        assert not marker.exists()
        assert len(loaded.modules) == 1
