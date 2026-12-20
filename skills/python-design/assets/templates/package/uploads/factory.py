"""Builds the uploads object graph at the edge; the only module that names SQLite."""

from typing import TYPE_CHECKING

from uploads.domain import UploadOptions
from uploads.repository import SqliteUploadRepository
from uploads.services import UploadCommand, UploadService

if TYPE_CHECKING:
    from pathlib import Path


def create_upload_command(
    database_path: Path, upload_options: UploadOptions | None = None
) -> UploadCommand:
    upload_options = upload_options or UploadOptions()
    upload_repository = SqliteUploadRepository(database_path=database_path)
    upload_repository.create_schema()
    upload_service = UploadService(
        upload_repository=upload_repository,
        upload_options=upload_options,
    )
    return UploadCommand(upload_service=upload_service)
