"""Command-line entry: stores the given files' metadata in a SQLite database.

Exits 0 when every upload was stored, 1 when the policy rejected some, and 2 when
storage failed, for example on a duplicate filename.
"""

import argparse
import logging
import logging.config
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self, TextIO

from uploads.domain import Upload
from uploads.errors import UploadError
from uploads.factory import create_upload_command

if TYPE_CHECKING:
    from collections.abc import Sequence


@dataclass(slots=True, kw_only=True, frozen=True)
class StandardStreams:
    stdout: TextIO
    stderr: TextIO

    @classmethod
    def auto(cls) -> Self:
        return cls(stdout=sys.stdout, stderr=sys.stderr)

    def write_output(self, text: str) -> None:
        self.stdout.write(text)

    def write_error(self, text: str) -> None:
        self.stderr.write(text)


def create_logging_config(level: str) -> dict[str, object]:
    return {
        'version': 1,
        'disable_existing_loggers': False,
        'formatters': {'plain': {'format': '%(asctime)s %(levelname)s %(name)s %(message)s'}},
        'handlers': {'stderr': {'class': 'logging.StreamHandler', 'formatter': 'plain'}},
        'root': {'level': level, 'handlers': ['stderr']},
    }


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='uploads',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('database', type=Path)
    parser.add_argument('files', type=Path, nargs='+')
    parser.add_argument('--log-level', default='WARNING', choices=logging.getLevelNamesMapping())
    return parser


def read_upload(path: Path) -> Upload:
    return Upload(filename=path.name, size=path.stat().st_size)


def main(argv: Sequence[str] | None = None, *, streams: StandardStreams | None = None) -> int:
    streams = streams or StandardStreams.auto()
    arguments = create_parser().parse_args(argv)
    logging.config.dictConfig(create_logging_config(arguments.log_level))
    upload_command = create_upload_command(arguments.database)
    uploads = list(map(read_upload, arguments.files))
    try:
        receipt = upload_command.run_upload_command(uploads)
    except UploadError as error:
        streams.write_error(f'{error}\n')
        return 2

    stored_count = len(receipt.stored_uploads)
    rejected_count = len(receipt.upload_problems)
    streams.write_output(f'stored\t{stored_count}\nrejected\t{rejected_count}\n')
    return 1 if receipt.upload_problems else 0
