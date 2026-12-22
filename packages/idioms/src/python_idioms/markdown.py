"""Renders t-string templates as Markdown, processing each interpolated value.

The format spec of an interpolation is a directive, not a `format()` spec: `code`
wraps the value in a code span, `raw` inserts it untouched, and no spec inserts it as
text. A table-cell renderer also escapes pipes and folds newlines, so a multi-line
pattern still fits one row.
"""

from dataclasses import dataclass
from string.templatelib import convert
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from string.templatelib import Interpolation, Template


def format_code_span(text: str) -> str:
    fence = '``' if '`' in text else '`'
    padding = ' ' if fence == '``' else ''
    return f'{fence}{padding}{text}{padding}{fence}'


@dataclass(slots=True, kw_only=True, frozen=True)
class MarkdownRenderer:
    table_cell: bool = False

    def prepare_text(self, text: str) -> str:
        if not self.table_cell:
            return text

        folded_text = ' '.join(text.split())
        return folded_text.replace('|', r'\|')

    def render_interpolation(self, interpolation: Interpolation[object]) -> str:
        converted = convert(interpolation.value, interpolation.conversion)
        if interpolation.format_spec == 'raw':
            return str(converted)

        text = self.prepare_text(str(converted))
        if interpolation.format_spec == 'code':
            return format_code_span(text)

        return text

    def render_part(self, part: str | Interpolation[object]) -> str:
        if isinstance(part, str):
            return part

        return self.render_interpolation(part)

    def render(self, template: Template) -> str:
        return ''.join(map(self.render_part, template))


TABLE_CELL_RENDERER = MarkdownRenderer(table_cell=True)
DOCUMENT_RENDERER = MarkdownRenderer()
