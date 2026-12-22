"""One symbol's definition or section, cleaned and rendered as Markdown."""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_docs_mcp.core.exception import MissingAnchorError
from python_docs_mcp.schemas.domain_types import DocumentationUrl
from python_docs_mcp.services.extraction import extract_markdown
from python_docs_mcp.testing.samples import FILLER_SENTENCE, OS_PATH_PAGE


class TestExtractMarkdown:
    page_url = 'https://docs.python.org/3.13/library/os.path.html'
    chrome_texts = ('tracking()', 'display: none', 'sitenav', '#os.path.join)')
    kept_texts = st.sampled_from((
        'os.path.join(path, \\*paths)',
        'Join one or more path segments',
        '(https://docs.python.org/3.13/library/os.html#os.sep)',
    ))
    definition_dropped_texts = st.sampled_from((*chrome_texts, 'isfile'))
    section_dropped_texts = st.sampled_from(chrome_texts)

    def extract_anchor(self, anchor: str) -> str:
        url = DocumentationUrl(text=f'{self.page_url}#{anchor}')
        return extract_markdown(OS_PATH_PAGE.encode(), url)

    @given(expected=kept_texts)
    def test_definition_keeps_signature_body_and_absolute_links(self, *, expected: str) -> None:
        assert expected in self.extract_anchor('os.path.join')

    @given(unexpected=definition_dropped_texts)
    def test_definition_drops_chrome_and_neighbors(self, *, unexpected: str) -> None:
        assert unexpected not in self.extract_anchor('os.path.join')

    @given(unexpected=section_dropped_texts)
    def test_section_drops_script_style_and_nav(self, *, unexpected: str) -> None:
        assert unexpected not in self.extract_anchor('module-os.path')

    def test_module_anchor_returns_the_enclosing_section(self) -> None:
        section = self.extract_anchor('module-os.path')
        assert FILLER_SENTENCE.strip() in section
        assert 'os.path.isfile(path)' in section

    def test_missing_anchor_is_reported(self) -> None:
        with pytest.raises(MissingAnchorError):
            self.extract_anchor('os.path.nothing')
