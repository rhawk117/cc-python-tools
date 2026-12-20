"""Upload storage: the Protocol services depend on and its SQLite implementation.

Only the factory imports SqliteUploadRepository. A duplicate filename surfaces as
DuplicateUploadError and rolls back the whole batch.
"""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from uploads.domain import StoredUpload
from uploads.errors import DuplicateUploadError

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence
    from pathlib import Path

    from uploads.domain import Upload

CREATE_UPLOAD_TABLE = (
    'CREATE TABLE IF NOT EXISTS upload '
    '(filename TEXT PRIMARY KEY, size INTEGER NOT NULL CHECK (size >= 0))'
)
INSERT_UPLOAD = 'INSERT INTO upload (filename, size) VALUES (:filename, :size)'
SELECT_UPLOAD = 'SELECT filename, size FROM upload WHERE filename = :filename'


@runtime_checkable
class UploadRepository(Protocol):
    def save_uploads(self, uploads: Sequence[Upload]) -> list[StoredUpload]: ...

    def get_by_filename(self, filename: str) -> StoredUpload | None: ...


@contextmanager
def open_upload_transaction(database_path: Path) -> Generator[sqlite3.Connection]:
    database = sqlite3.connect(database_path, autocommit=False)
    with closing(database) as connection, connection:
        try:
            yield connection
        except sqlite3.IntegrityError as error:
            raise DuplicateUploadError(database_path=database_path) from error


@dataclass(slots=True, kw_only=True, frozen=True)
class SqliteUploadRepository:
    database_path: Path

    def create_schema(self) -> None:
        with open_upload_transaction(self.database_path) as connection:
            connection.execute(CREATE_UPLOAD_TABLE)

    def save_uploads(self, uploads: Sequence[Upload]) -> list[StoredUpload]:
        with open_upload_transaction(self.database_path) as connection:
            connection.executemany(INSERT_UPLOAD, map(asdict, uploads))

        return [StoredUpload(filename=upload.filename, size=upload.size) for upload in uploads]

    def get_by_filename(self, filename: str) -> StoredUpload | None:
        with open_upload_transaction(self.database_path) as connection:
            row = connection.execute(SELECT_UPLOAD, {'filename': filename}).fetchone()

        if not row:
            return None

        stored_filename, size = row
        return StoredUpload(filename=stored_filename, size=size)
