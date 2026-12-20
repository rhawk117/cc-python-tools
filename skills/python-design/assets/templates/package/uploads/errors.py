"""One exception class per way storing uploads can fail."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


class UploadError(Exception):
    pass


class EmptyUploadError(UploadError):
    def __init__(self, *, filename: str) -> None:
        self.filename = filename
        super().__init__(f'{filename} is empty')


class UploadTooLargeError(UploadError):
    def __init__(self, *, filename: str, limit: int) -> None:
        self.filename = filename
        self.limit = limit
        super().__init__(f'{filename} exceeds {limit} bytes')


class UnsupportedUploadTypeError(UploadError):
    def __init__(self, *, suffix: str) -> None:
        self.suffix = suffix
        super().__init__(f'{suffix} uploads are not supported')


class DuplicateUploadError(UploadError):
    def __init__(self, *, database_path: Path) -> None:
        self.database_path = database_path
        super().__init__(f'an upload in this batch is already stored in {database_path}')
