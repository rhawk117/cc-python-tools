"""Documentation failures whose messages are safe to show the calling model."""

from python_agent_tools_core.core.exception import PythonAgentToolsError


class DocumentationToolsError(PythonAgentToolsError):
    pass


class AmbiguousUrlError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__(
            'Encoded, ambiguous, whitespace, or control characters are not allowed'
            ' in documentation URLs.'
        )


class ForeignUrlError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('URL must use https://docs.python.org without a query.')


class UnversionedUrlError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('A versioned documentation page path is required.')


class UnsupportedInventoryError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('Unsupported or malformed Sphinx inventory header.')


class CorruptInventoryError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('The documentation inventory is corrupt or incomplete.')


class InventoryTooLargeError(DocumentationToolsError):
    def __init__(self, *, limit: int) -> None:
        self.limit = limit
        super().__init__(f'Expanded inventory exceeds {limit} bytes.')


class InventoryEntryLimitError(DocumentationToolsError):
    def __init__(self, *, limit: int) -> None:
        self.limit = limit
        super().__init__(f'Documentation inventory exceeds {limit} entries.')


class UnparseableInventoryError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('Could not parse the official Python inventory.')


class MalformedInventoryError(DocumentationToolsError):
    def __init__(self, *, malformed: int, total: int) -> None:
        self.malformed = malformed
        self.total = total
        super().__init__(f'{malformed} of {total} Python inventory entries have unusable URLs.')


class EmptyInventoryError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('The inventory contains no standard-library symbols.')


class MissingDefinitionBodyError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('The documented symbol has no definition body.')


class MissingAnchorError(DocumentationToolsError):
    def __init__(self, *, fragment: str) -> None:
        self.fragment = fragment
        super().__init__(f'Anchor {fragment!r} is missing from the official page.')


class MissingSectionError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__("The symbol's documentation section is missing.")


class EmptyExtractionError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('The extracted documentation is empty.')


class DownloadTooLargeError(DocumentationToolsError):
    def __init__(self, *, limit: int) -> None:
        self.limit = limit
        super().__init__(f'Documentation response exceeds {limit} bytes.')


class UpstreamStatusError(DocumentationToolsError):
    def __init__(self, *, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f'Official documentation returned HTTP {status_code}.')


class PageNotFoundError(DocumentationToolsError):
    def __init__(self, *, url: str) -> None:
        self.url = url
        super().__init__(f'Official documentation has no page at {url}.')


class VersionNotPublishedError(DocumentationToolsError):
    def __init__(self, *, version: str) -> None:
        self.version = version
        super().__init__(
            f'Python {version} documentation is not published. Read requires-python'
            ' in pyproject.toml or .python-version for the project version.'
        )


class RetrievalFailedError(DocumentationToolsError):
    def __init__(self, *, url: str) -> None:
        self.url = url
        super().__init__(f'Could not reach the official documentation at {url}.')


class FillTimeoutError(DocumentationToolsError):
    def __init__(self, *, seconds: float) -> None:
        self.seconds = seconds
        super().__init__(f'Documentation retrieval exceeded its {seconds:g}s deadline.')


class FillInterruptedError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('Documentation retrieval was interrupted; retry the call.')


class CallDeadlineExceededError(DocumentationToolsError):
    def __init__(self, *, seconds: float) -> None:
        self.seconds = seconds
        super().__init__(f'The call exceeded its {seconds:g}s deadline; retry shortly.')


class UnknownSymbolError(DocumentationToolsError):
    def __init__(self, *, symbol: str, suggestions: list[str]) -> None:
        self.symbol = symbol
        self.suggestions = tuple(suggestions)
        hint = f' Closest names: {", ".join(suggestions)}.' if suggestions else ''
        super().__init__(
            f'Unknown symbol {symbol!r} for this Python version.{hint}'
            ' Use search_python_docs to find exact names.'
        )


class OffsetOutOfRangeError(DocumentationToolsError):
    def __init__(self, *, offset: int, length: int) -> None:
        self.offset = offset
        self.length = length
        super().__init__(
            f'Offset {offset} is at or past the end of the section ({length} characters).'
        )


class CapacityError(DocumentationToolsError, ValueError):
    def __init__(self, *, larger: str, smaller: str) -> None:
        self.larger = larger
        self.smaller = smaller
        super().__init__(f'{larger} must be at least {smaller}')


class ServiceUnavailableError(DocumentationToolsError):
    def __init__(self) -> None:
        super().__init__('The documentation service is not running, so nothing can be completed.')
