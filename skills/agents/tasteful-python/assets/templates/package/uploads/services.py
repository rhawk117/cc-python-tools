"""Storing uploads in batches, and the command that runs and logs it."""

from dataclasses import dataclass, field
from itertools import batched, chain, compress
from operator import is_none
from typing import TYPE_CHECKING

from uploads.domain import UploadOptions, UploadReceipt
from uploads.log import UploadLog
from uploads.policy import UploadPolicy

if TYPE_CHECKING:
    from collections.abc import Sequence

    from uploads.domain import Upload, UploadProblem
    from uploads.repository import UploadRepository


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadService:
    upload_repository: UploadRepository
    upload_options: UploadOptions = field(default_factory=UploadOptions)

    def get_upload_problem(self, upload: Upload) -> UploadProblem | None:
        policy = UploadPolicy(upload=upload, options=self.upload_options)
        return policy.get_storage_problem()

    def store_uploads(self, uploads: Sequence[Upload]) -> UploadReceipt:
        upload_problems = list(map(self.get_upload_problem, uploads))
        accepted_uploads = compress(uploads, map(is_none, upload_problems))
        batch_size = self.upload_options.batch_size
        upload_batches = batched(accepted_uploads, batch_size, strict=False)
        stored_batches = map(self.upload_repository.save_uploads, upload_batches)
        return UploadReceipt(
            stored_uploads=list(chain.from_iterable(stored_batches)),
            upload_problems=list(filter(None, upload_problems)),
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadCommand:
    upload_service: UploadService
    upload_log: UploadLog = field(default_factory=UploadLog)

    def run_upload_command(self, uploads: Sequence[Upload]) -> UploadReceipt:
        receipt = self.upload_service.store_uploads(uploads)
        self.upload_log.log_upload_receipt(receipt)
        return receipt
