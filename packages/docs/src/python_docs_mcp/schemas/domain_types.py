"""Validated documentation versions, official URLs, and the per-version symbol index."""

from dataclasses import dataclass
from urllib.parse import urldefrag, urlsplit

from python_agent_tools_core.schemas.version import PythonVersion, python_version_violation

from python_docs_mcp.core.exception import (
    AmbiguousUrlError,
    ForeignUrlError,
    UnversionedUrlError,
)

DOCUMENTATION_HOST = 'docs.python.org'

type UrlViolation = AmbiguousUrlError | ForeignUrlError | UnversionedUrlError


def documentation_base_url(version: PythonVersion) -> str:
    return f'https://{DOCUMENTATION_HOST}/{version.text}/'


def has_unsafe_characters(url: str) -> bool:
    return not url.isprintable() or any(map(str.isspace, url)) or '\\' in url


def has_ambiguous_path(path: str) -> bool:
    return '%' in path or not {'.', '..'}.isdisjoint(path.split('/'))


def ambiguous_url_violation(url: str) -> AmbiguousUrlError | None:
    if has_unsafe_characters(url):
        return AmbiguousUrlError()

    try:
        path = urlsplit(url).path
    except ValueError:
        return AmbiguousUrlError()

    if has_ambiguous_path(path):
        return AmbiguousUrlError()

    return None


def is_official_origin(url: str) -> bool:
    parsed = urlsplit(url)
    return (
        parsed.scheme == 'https'
        and parsed.netloc == DOCUMENTATION_HOST
        and '?' not in urldefrag(url).url
    )


def documentation_url_violation(url: str) -> UrlViolation | None:
    if (ambiguity := ambiguous_url_violation(url)) is not None:
        return ambiguity
    if not is_official_origin(url):
        return ForeignUrlError()
    version_text, _, page = urlsplit(url).path.removeprefix('/').partition('/')
    if not page or python_version_violation(version_text) is not None:
        return UnversionedUrlError()
    return None


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentationUrl:
    text: str

    @property
    def path(self) -> str:
        return urlsplit(self.text).path

    @property
    def version(self) -> PythonVersion:
        return PythonVersion(text=self.path.split('/')[1])

    @property
    def page_path(self) -> str:
        return self.path.removeprefix('/').partition('/')[2]

    @property
    def fragment(self) -> str:
        return urldefrag(self.text).fragment

    @property
    def page_url(self) -> DocumentationUrl:
        return DocumentationUrl(text=urldefrag(self.text).url)


def create_documentation_url(text: str) -> DocumentationUrl | UrlViolation:
    return documentation_url_violation(text) or DocumentationUrl(text=text)


@dataclass(frozen=True, slots=True, kw_only=True)
class Symbol:
    name: str
    kind: str
    source_url: DocumentationUrl


@dataclass(frozen=True, slots=True, kw_only=True)
class SymbolIndex:
    documentation_version: str
    symbols: dict[str, Symbol]
