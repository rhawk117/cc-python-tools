"""Upload values: what arrives, what is stored, and the options that judge them."""

from dataclasses import dataclass
from pathlib import PurePath
from typing import TYPE_CHECKING, Self

from uploads.errors import (
    EmptyUploadError,
    UnsupportedUploadTypeError,
    UploadTooLargeError,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

type UploadProblem = EmptyUploadError | UploadTooLargeError | UnsupportedUploadTypeError


@dataclass(slots=True, kw_only=True, frozen=True)
class Upload:
    filename: str
    size: int

    @property
    def suffix(self) -> str:
        return PurePath(self.filename).suffix.lower()


@dataclass(slots=True, kw_only=True, frozen=True)
class StoredUpload:
    filename: str
    size: int


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadOptions:
    max_bytes: int = 10_000_000
    allowed_suffixes: tuple[str, ...] = ('.png', '.jpg')
    batch_size: int = 100

    @classmethod
    def for_documents(cls) -> Self:
        return cls(max_bytes=50_000_000, allowed_suffixes=('.pdf', '.md'))


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadReceipt:
    stored_uploads: Sequence[StoredUpload]
    upload_problems: Sequence[UploadProblem]
