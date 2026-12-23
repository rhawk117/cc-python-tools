"""Unit tests for parsing citations, quotes and uncited table rows out of Markdown."""

from dataclasses import dataclass

from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.schemas.citations import Citation
from python_facts_mcp.services.citations.markdown import find_uncited_rows, parse_citations


@dataclass(slots=True, kw_only=True, frozen=True)
class ParseCase:
    text: str
    expected: tuple[Citation, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class RowCase:
    text: str
    expected: tuple[int, ...]


def cited(
    path: str, lines: tuple[int, int], quote: str | None = None, *, document_line: int = 1
) -> Citation:
    start, end = lines
    return Citation(document_line=document_line, path=path, start=start, end=end, quote=quote)


class TestParseCitations:
    cases = st.sampled_from((
        ParseCase(
            text='- Location: src/x.py:12 `def render(self)`',
            expected=(cited('src/x.py', (12, 12), 'def render(self)'),),
        ),
        ParseCase(
            text='| src/x.py:12 | `raise Error` | fact |',
            expected=(cited('src/x.py', (12, 12), 'raise Error'),),
        ),
        ParseCase(
            text='src/a.py:3 `alpha` and src/b.py:7-9 `beta`',
            expected=(cited('src/a.py', (3, 3), 'alpha'), cited('src/b.py', (7, 9), 'beta')),
        ),
        ParseCase(
            text='src/a.py:3 then src/b.py:4 `beta`',
            expected=(cited('src/a.py', (3, 3)), cited('src/b.py', (4, 4), 'beta')),
        ),
        ParseCase(
            text='See src/shop/orders.py:42-47.',
            expected=(cited('src/shop/orders.py', (42, 47)),),
        ),
        ParseCase(
            text='- Location: `src/x.py:12` `def render(self)`',
            expected=(cited('src/x.py', (12, 12), 'def render(self)'),),
        ),
        ParseCase(
            text=r'| src/x.py:3 | `def find(key: str) -> int \| None` | fact |',
            expected=(cited('src/x.py', (3, 3), 'def find(key: str) -> int | None'),),
        ),
        ParseCase(
            text='# Review\n\nsrc/x.py:5 `x`\n',
            expected=(cited('src/x.py', (5, 5), 'x', document_line=3),),
        ),
        ParseCase(
            text='```python\nstub src/a.py:1\n```\nsrc/x.py:4\n',
            expected=(cited('src/x.py', (4, 4), document_line=4),),
        ),
        ParseCase(
            text='~~~~ mermaid\nsrc/a.py:1\n~~~\n```\n~~~~\nsrc/x.py:6\n',
            expected=(cited('src/x.py', (6, 6), document_line=6),),
        ),
        ParseCase(text='```\nsrc/a.py:1\n', expected=()),
        ParseCase(
            text='    ```\nsrc/x.py:2\n',
            expected=(cited('src/x.py', (2, 2), document_line=2),),
        ),
        ParseCase(
            text='\t~~~\nsrc/x.py:2\n',
            expected=(cited('src/x.py', (2, 2), document_line=2),),
        ),
        ParseCase(text='```\n    ```\nsrc/a.py:1\n', expected=()),
        ParseCase(text='~~~\n\t~~~\nsrc/a.py:1\n', expected=()),
        ParseCase(
            text='```a`b\nsrc/x.py:2\n',
            expected=(cited('src/x.py', (2, 2), document_line=2),),
        ),
        ParseCase(text='notes.md:3, src/x.pyi:4, src/x.py.bak:5, src/x.py', expected=()),
    ))

    @given(case=cases)
    def test_finds_citations_and_their_quotes(self, *, case: ParseCase) -> None:
        assert parse_citations(case.text) == case.expected


class TestFindUncitedRows:
    cases = st.sampled_from((
        RowCase(
            text=(
                '| Citation | Quote | Fact |\n'
                '| --- | --- | --- |\n'
                '| src/x.py:3 | `alpha` | fact |\n'
                '| src/x.py:L4 | `beta` | fact |\n'
                '| src/x.py#L5 | `gamma` | fact |\n'
            ),
            expected=(4, 5),
        ),
        RowCase(text='| Lens | Fact |\n|:---|---:|\n| state | none found |\n', expected=(3,)),
        RowCase(text='```\n| src/x.py#L1 | `alpha` | fact |\n```\n', expected=()),
        RowCase(text='See src/x.py#L4 for details.\n', expected=()),
        RowCase(text='  | src/x.py#L2 | `alpha` | fact |\n', expected=(1,)),
        RowCase(text='| src/x.py#L2 | `alpha` | fact |\n---\n', expected=(1,)),
        RowCase(text='| src/a.py#L1 | `alpha` | see src/b.py:4 `beta` |\n', expected=()),
    ))

    @given(case=cases)
    def test_finds_data_rows_without_a_citation(self, *, case: RowCase) -> None:
        assert find_uncited_rows(case.text) == case.expected
