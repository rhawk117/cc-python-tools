"""Integration tests for checking cited files, lines and quotes against a project on disk."""

from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_agent_tools_core.core.exception import PathOutsideProjectError
from python_agent_tools_core.services.project_root import ProjectRoot
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_facts_mcp.core.exception import (
    CitationDocumentMissingError,
    CitationDocumentUnreadableError,
)
from python_facts_mcp.schemas.citations import CitationOptions
from python_facts_mcp.services.citations.checking import CitationChecker, quote_matches
from python_facts_mcp.services.parsing.sources import read_source

if TYPE_CHECKING:
    from pathlib import Path

    from python_facts_mcp.schemas.citations import CitationProblem, CitationReport
    from python_facts_mcp.schemas.sources import SourceFile

ORDERS = """\
class OrderError(Exception):
    pass


def place_order(
    quantity: int,
) -> int:
    if quantity < 1:
        raise OrderError('quantity must be positive')
    return quantity
"""


@dataclass(slots=True, kw_only=True, frozen=True)
class FailingCase:
    citation: str
    problem: CitationProblem


@dataclass(slots=True, kw_only=True, frozen=True)
class RecordingReader:
    paths: list[Path] = field(default_factory=list)

    def read(self, root: ProjectRoot, path: Path) -> SourceFile:
        self.paths.append(path)
        return read_source(root, path)


def create_shop(base: Path) -> ProjectBuilder:
    project = ProjectBuilder(root=base.joinpath('project'))
    project.write('src/shop/orders.py', ORDERS)
    base.joinpath('outside.py').write_text(ORDERS, encoding='utf-8')
    return project


def create_checker(project: ProjectBuilder) -> CitationChecker:
    return CitationChecker(root=ProjectRoot(path=project.root))


@dataclass(slots=True, kw_only=True, frozen=True)
class UndecodableFile:
    path: str
    content: bytes


@dataclass(slots=True, kw_only=True, frozen=True)
class RecordingHarness:
    root: ProjectRoot
    reader: RecordingReader
    checker: CitationChecker


UNDECODABLE_FILES = (
    UndecodableFile(path='src/shop/latin.py', content=b'name = 1\nlabel = "caf\xe9"\n'),
    UndecodableFile(path='src/shop/unknown.py', content=b'# coding: no-such-codec\nname = 1\n'),
    UndecodableFile(path='src/shop/rot13.py', content=b'# coding: rot13\nname = 1\n'),
)


def count_problems(report: CitationReport) -> Counter[CitationProblem]:
    return Counter(failure.problem for failure in report.failures)


@pytest.fixture
def shop(tmp_path: Path) -> ProjectBuilder:
    return create_shop(tmp_path)


@pytest.fixture(scope='module')
def shared_checker(tmp_path_factory: pytest.TempPathFactory) -> CitationChecker:
    return create_checker(create_shop(tmp_path_factory.mktemp('shop')))


@pytest.fixture(scope='module')
def undecodable_checker(tmp_path_factory: pytest.TempPathFactory) -> CitationChecker:
    shop = create_shop(tmp_path_factory.mktemp('undecodable'))
    for undecodable in UNDECODABLE_FILES:
        shop.root.joinpath(undecodable.path).write_bytes(undecodable.content)

    return create_checker(shop)


class TestQuoteMatches:
    words = st.lists(st.text(alphabet='abc():,', min_size=1), min_size=1, max_size=8)
    gaps = st.text(alphabet=' \t', min_size=1, max_size=4)

    @given(words=words, gap=gaps)
    def test_whitespace_layout_does_not_matter(self, *, words: list[str], gap: str) -> None:
        assert quote_matches(gap.join(words), tuple(words))

    @given(words=words)
    def test_text_that_is_not_in_the_lines_does_not_match(self, *, words: list[str]) -> None:
        assert not quote_matches(' '.join((*words, 'absent')), tuple(words))


class TestCheckText:
    holding_citations = st.sampled_from((
        "src/shop/orders.py:9 `raise OrderError('quantity`",
        'src/shop/orders.py:5-10 `return quantity`',
        'src/shop/orders.py:5-7 `place_order(  quantity: int,`',
        'src/shop/orders.py:6 `int`',
    ))
    failing_cases = st.sampled_from((
        FailingCase(citation='src/shop/orders.py:11 `return`', problem='line_out_of_range'),
        FailingCase(citation='src/shop/orders.py:0-1 `class`', problem='line_out_of_range'),
        FailingCase(citation='src/shop/orders.py:9-5 `raise`', problem='line_out_of_range'),
        FailingCase(citation='src/shop/orders.py:11', problem='line_out_of_range'),
        FailingCase(citation='src/shop/orders.py:9', problem='missing_quote'),
        FailingCase(citation='src/shop/orders.py:6 `  t  `', problem='missing_quote'),
        FailingCase(citation='src/shop/orders.py:1 `pass`', problem='quote_not_found'),
        FailingCase(citation='src/shop/orders.py:9 `raise ValueError`', problem='quote_not_found'),
        FailingCase(citation='src/shop/absent.py:1 `pass`', problem='missing_file'),
        FailingCase(citation='../outside.py:1 `class`', problem='outside_workspace'),
        FailingCase(citation='/etc/outside.py:1 `class`', problem='outside_workspace'),
    ))

    @pytest.fixture
    def one_character_checker(self, shop: ProjectBuilder) -> CitationChecker:
        options = CitationOptions(minimum_quote_characters=1)
        return CitationChecker(root=ProjectRoot(path=shop.root), options=options)

    @given(citation=holding_citations)
    def test_citation_that_holds_passes(
        self, shared_checker: CitationChecker, *, citation: str
    ) -> None:
        report = shared_checker.check_text(citation, 'review.md')

        assert report.checked == 1
        assert report.passed

    @given(case=failing_cases)
    def test_failing_citation_is_listed_with_its_reason(
        self, shared_checker: CitationChecker, *, case: FailingCase
    ) -> None:
        report = shared_checker.check_text(case.citation, 'review.md')

        assert count_problems(report) == Counter([case.problem])
        assert not report.passed

    def test_only_the_failing_citation_is_listed(self, shop: ProjectBuilder) -> None:
        text = 'src/shop/orders.py:2 `pass`\nsrc/shop/orders.py:40 `pass`\n'

        report = create_checker(shop).check_text(text, 'review.md')

        listed = {(failure.citation.document_line, failure.problem) for failure in report.failures}
        assert report.checked == 2
        assert listed == {(2, 'line_out_of_range')}

    def test_table_row_without_a_citation_fails_the_report(self, shop: ProjectBuilder) -> None:
        text = '| src/shop/orders.py:2 | `pass` |\n| src/shop/orders.py#L2 | `pass` |\n'

        report = create_checker(shop).check_text(text, 'review.md')

        [uncited_row] = report.uncited_rows
        assert uncited_row == 2
        assert not report.failures
        assert not report.passed

    def test_passed_is_part_of_the_serialized_report(self, shop: ProjectBuilder) -> None:
        report = create_checker(shop).check_text('no citations', 'review.md')

        assert report.model_dump() == {
            'document': 'review.md',
            'checked': 0,
            'failures': (),
            'uncited_rows': (),
            'passed': True,
        }

    def test_minimum_quote_length_comes_from_the_options(
        self, one_character_checker: CitationChecker
    ) -> None:
        report = one_character_checker.check_text('src/shop/orders.py:6 `:`', 'review.md')

        assert report.passed


class TestCitedFile:
    undecodable_files = st.sampled_from(UNDECODABLE_FILES)

    @pytest.fixture
    def shop_with_link(self, shop: ProjectBuilder) -> ProjectBuilder:
        shop.root.joinpath('src/shop/link.py').symlink_to(shop.root.parent.joinpath('outside.py'))
        return shop

    @pytest.fixture
    def recording_harness(self, shop_with_link: ProjectBuilder) -> RecordingHarness:
        root = ProjectRoot(path=shop_with_link.root)
        reader = RecordingReader()
        checker = CitationChecker(root=root, source_reader=reader)
        return RecordingHarness(root=root, reader=reader, checker=checker)

    @pytest.fixture
    def shop_with_folder(self, shop: ProjectBuilder) -> ProjectBuilder:
        shop.root.joinpath('src/shop/folder.py').mkdir()
        return shop

    def test_outside_file_is_not_read(self, recording_harness: RecordingHarness) -> None:
        text = '../outside.py:1 `class`\nsrc/shop/link.py:1 `class`\nsrc/shop/orders.py:2 `pass`'

        report = recording_harness.checker.check_text(text, 'review.md')

        assert count_problems(report) == Counter({'outside_workspace': 2})
        [read_path] = recording_harness.reader.paths
        assert read_path == recording_harness.root.resolve('src/shop/orders.py')

    def test_folder_is_a_missing_file(self, shop_with_folder: ProjectBuilder) -> None:
        checker = create_checker(shop_with_folder)

        report = checker.check_text('src/shop/folder.py:1 `class`', 'review.md')

        assert count_problems(report) == Counter(['missing_file'])

    @given(undecodable=undecodable_files)
    def test_undecodable_file_is_a_problem_not_a_crash(
        self, undecodable_checker: CitationChecker, *, undecodable: UndecodableFile
    ) -> None:
        report = undecodable_checker.check_text(f'{undecodable.path}:1 `name`', 'review.md')

        assert count_problems(report) == Counter(['unreadable_file'])


class TestCheckDocument:
    @pytest.fixture
    def reviewed_shop(self, shop: ProjectBuilder) -> ProjectBuilder:
        shop.write('review/REVIEW.md', '- src/shop/orders.py:2 `pass`\n')
        shop.root.joinpath('review/LATIN.md').write_bytes(b'caf\xe9\n')
        return shop

    def test_document_is_named_relative_to_the_project(self, reviewed_shop: ProjectBuilder) -> None:
        requested = str(reviewed_shop.root.joinpath('review/REVIEW.md'))

        report = create_checker(reviewed_shop).check_document(requested)

        assert report.document == 'review/REVIEW.md'
        assert report.checked == 1
        assert report.passed

    def test_missing_document_is_reported(self, reviewed_shop: ProjectBuilder) -> None:
        with pytest.raises(CitationDocumentMissingError):
            create_checker(reviewed_shop).check_document('review/ABSENT.md')

    def test_undecodable_document_is_reported(self, reviewed_shop: ProjectBuilder) -> None:
        with pytest.raises(CitationDocumentUnreadableError) as caught:
            create_checker(reviewed_shop).check_document('review/LATIN.md')

        assert caught.value.document == 'review/LATIN.md'

    def test_document_outside_the_project_is_refused(self, reviewed_shop: ProjectBuilder) -> None:
        with pytest.raises(PathOutsideProjectError):
            create_checker(reviewed_shop).check_document('../outside.py')
