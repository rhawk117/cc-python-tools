"""Citations, their quotes and uncited table rows in Markdown, outside fenced blocks."""

import re
from itertools import chain, pairwise
from typing import TYPE_CHECKING

from python_agent_tools_core.services.fences import advance_fence

from python_facts_mcp.schemas.citations import Citation

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_agent_tools_core.services.fences import Fence

CITATION = re.compile(
    r"""
    (?<![\w./-])
    (?P<tick>`)?
    (?P<path>[\w./-]++(?<=\.py))
    :(?P<start>\d++)
    (?:-(?P<end>\d++))?
    (?(tick)`)
    """,
    re.VERBOSE,
)
QUOTE = re.compile(r'`(?P<quote>[^`]++)`')
SEPARATOR_CHARACTERS = frozenset('|:- \t')

type NumberedLine = tuple[int, str]

END_OF_DOCUMENT: NumberedLine = (0, '')


def number_unfenced_lines(text: str) -> Iterator[NumberedLine]:
    fence: Fence | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        open_before = fence
        fence = advance_fence(fence, line)
        if open_before is None and fence is None:
            yield number, line


def unescape_table_pipes(text: str) -> str:
    return text.replace('\\|', '|')


def find_quote(line: str, start: int, end: int) -> str | None:
    if found := QUOTE.search(line, start, end):
        return unescape_table_pipes(found['quote'])

    return None


def create_citation(document_line: int, match: re.Match[str], quote: str | None) -> Citation:
    start = int(match['start'])
    end = int(match['end'] or start)
    return Citation(
        document_line=document_line, path=match['path'], start=start, end=end, quote=quote
    )


def parse_line_citations(document_line: int, line: str) -> Iterator[Citation]:
    matches = tuple(CITATION.finditer(line))
    boundaries = (*(match.start() for match in matches), len(line))
    for match, quote_end in zip(matches, boundaries[1:], strict=True):
        quote = find_quote(line, match.end(), quote_end)
        yield create_citation(document_line, match, quote)


def parse_citations(text: str) -> tuple[Citation, ...]:
    lines = number_unfenced_lines(text)
    per_line = (parse_line_citations(number, line) for number, line in lines)
    return tuple(chain.from_iterable(per_line))


def is_table_row(line: str) -> bool:
    return line.lstrip().startswith('|')


def is_separator_row(line: str) -> bool:
    stripped = line.strip()
    dashed = '-' in stripped and SEPARATOR_CHARACTERS.issuperset(stripped)
    return dashed and is_table_row(stripped)


def is_data_row(line: str, following: str) -> bool:
    if not is_table_row(line) or is_separator_row(line):
        return False

    return not is_separator_row(following)


def select_data_rows(text: str) -> Iterator[NumberedLine]:
    numbered = pairwise((*number_unfenced_lines(text), END_OF_DOCUMENT))
    for (number, line), (_, following) in numbered:
        if is_data_row(line, following):
            yield number, line


def find_uncited_rows(text: str) -> tuple[int, ...]:
    rows = select_data_rows(text)
    return tuple(number for number, line in rows if not CITATION.search(line))
