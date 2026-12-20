"""Everything an upload knows about its own validity."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from uploads.domain import UploadOptions
from uploads.errors import (
    EmptyUploadError,
    UnsupportedUploadTypeError,
    UploadTooLargeError,
)

if TYPE_CHECKING:
    from uploads.domain import Upload, UploadProblem


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadPolicy:
    upload: Upload
    options: UploadOptions = field(default_factory=UploadOptions)

    @property
    def is_empty(self) -> bool:
        return self.upload.size == 0

    @property
    def is_oversized(self) -> bool:
        return self.upload.size > self.options.max_bytes

    @property
    def has_allowed_type(self) -> bool:
        return self.upload.suffix in self.options.allowed_suffixes

    def get_storage_problem(self) -> UploadProblem | None:
        if self.is_empty:
            return EmptyUploadError(filename=self.upload.filename)

        if self.is_oversized:
            return UploadTooLargeError(
                filename=self.upload.filename,
                limit=self.options.max_bytes,
            )

        if not self.has_allowed_type:
            return UnsupportedUploadTypeError(suffix=self.upload.suffix)

        return None
