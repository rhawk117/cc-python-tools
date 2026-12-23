import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.core.exception import InvalidVersionError
from python_agent_tools_core.schemas.version import PythonVersion, create_python_version
from python_docs_mcp.core.exception import AmbiguousUrlError, ForeignUrlError, UnversionedUrlError
from python_docs_mcp.schemas.domain_types import (
    DocumentationUrl,
    ambiguous_url_violation,
    create_documentation_url,
    documentation_base_url,
)


class TestPythonVersion:
    valid_texts = st.integers(min_value=0, max_value=99).map('3.{}'.format)
    invalid_texts = st.sampled_from((
        '',
        '3',
        '3.',
        '3.00',
        '3.01',
        '3.100',
        '2.7',
        '4.1',
        '3.13.1',
        ' 3.13',
        '3.13\n',
        'x',
    ))

    @given(text=valid_texts)
    @example(text='3.0').via('lowest minor')
    @example(text='3.9').via('one-digit minor')
    @example(text='3.13').via('two-digit minor')
    @example(text='3.99').via('highest minor')
    def test_valid_version_is_built(self, *, text: str) -> None:
        assert create_python_version(text) == PythonVersion(text=text)

    @given(text=invalid_texts)
    def test_invalid_version_is_returned_as_an_error(self, *, text: str) -> None:
        result = create_python_version(text)

        assert isinstance(result, InvalidVersionError)
        assert repr(text) in str(result)

    def test_documentation_base_url_is_the_versioned_root(self) -> None:
        assert documentation_base_url(PythonVersion(text='3.13')) == 'https://docs.python.org/3.13/'

    def test_minor_is_the_number_after_the_major(self) -> None:
        assert PythonVersion(text='3.13').minor == 13


class TestDocumentationUrl:
    page = 'https://docs.python.org/3.13/library/os.html#os.getcwd'
    foreign_urls = st.sampled_from((
        'http://docs.python.org/3.13/library/os.html',
        'https://example.com/3.13/library/os.html',
        'https://evil.docs.python.org/3.13/library/os.html',
        'https://docs.python.org/3.13/library/os.html?x=1',
        'https://docs.python.org/3.13/library/os.html?x=1#a',
    ))
    unversioned_urls = st.sampled_from((
        'https://docs.python.org',
        'https://docs.python.org/3.13/',
        'https://docs.python.org/library/os.html',
        'https://docs.python.org/2.7/library/os.html',
        'https://docs.python.org/3.01/library/os.html',
    ))
    ambiguous_urls = st.sampled_from((
        'https://docs.python.org/3.13/library/%2e%2e/os.html',
        'https://docs.python.org/3.13/./library/os.html',
        'https://docs.python.org/3.13/library/../os.html',
        'https://docs.python.org/3.13/library/o s.html',
        'https://docs.python.org/3.13/library/os.html\n',
        'https://docs.python.org/3.13\\library/os.html',
        'https://docs.python.org/3.13/library/\x00os.html',
        'https://[',
        'https://docs.python.org[/3.13/',
    ))

    @pytest.fixture
    def url(self) -> DocumentationUrl:
        built = create_documentation_url(self.page)
        assert isinstance(built, DocumentationUrl)
        return built

    def test_valid_url_is_built(self, url: DocumentationUrl) -> None:
        assert url == DocumentationUrl(text=self.page)

    def test_parts_are_derived_from_the_text(self, url: DocumentationUrl) -> None:
        assert url.path == '/3.13/library/os.html'
        assert url.version == PythonVersion(text='3.13')
        assert url.page_path == 'library/os.html'
        assert url.fragment == 'os.getcwd'

    def test_page_url_drops_the_fragment(self, url: DocumentationUrl) -> None:
        assert url.page_url == DocumentationUrl(text='https://docs.python.org/3.13/library/os.html')

    @given(url=foreign_urls)
    def test_foreign_url_is_returned_as_an_error(self, *, url: str) -> None:
        assert isinstance(create_documentation_url(url), ForeignUrlError)

    @given(url=unversioned_urls)
    def test_unversioned_url_is_returned_as_an_error(self, *, url: str) -> None:
        assert isinstance(create_documentation_url(url), UnversionedUrlError)

    @given(url=ambiguous_urls)
    def test_ambiguous_url_is_returned_as_an_error(self, *, url: str) -> None:
        assert isinstance(create_documentation_url(url), AmbiguousUrlError)

    @given(url=ambiguous_urls)
    def test_ambiguity_violation_names_the_url(self, *, url: str) -> None:
        assert isinstance(ambiguous_url_violation(url), AmbiguousUrlError)

    def test_clean_url_has_no_ambiguity(self) -> None:
        assert ambiguous_url_violation(self.page) is None
