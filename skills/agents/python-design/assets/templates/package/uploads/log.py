"""The uploads domain logger: one intent method per event, kept out of the flow.

Every call passes stacklevel=2, so a record points at the line that called the
intent method, not at this module.
"""

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from uploads.domain import UploadReceipt


def create_upload_logger() -> logging.Logger:
    return logging.getLogger(__name__)


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadLog:
    logger: logging.Logger = field(default_factory=create_upload_logger)

    def log_upload_receipt(self, receipt: UploadReceipt) -> None:
        stored_count = len(receipt.stored_uploads)
        rejected_count = len(receipt.upload_problems)
        self.logger.info(
            'stored %d uploads, rejected %d', stored_count, rejected_count, stacklevel=2
        )
        for problem in receipt.upload_problems:
            self.logger.warning('rejected upload: %s', problem, stacklevel=2)
