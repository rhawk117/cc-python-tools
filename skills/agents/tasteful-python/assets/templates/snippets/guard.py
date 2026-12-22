"""Template: hand out a resource only inside the guard that makes it safe.

Copy the shape: the context manager owns acquire, commit and cleanup, and translates
the low-level error into the application's own. The staging file exists only inside
the guard, so a caller can neither leave a half-written report behind nor skip the
translation; an exception in the caller's block leaves the old report untouched.
"""

import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import IO, TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator


class ReportError(Exception):
    pass


class ReportWriteError(ReportError):
    def __init__(self, *, report_path: Path) -> None:
        self.report_path = report_path
        super().__init__(f'cannot write the report to {report_path}')


@contextmanager
def stage_report_file(report_path: Path) -> Generator[IO[str]]:
    with tempfile.NamedTemporaryFile(
        'w', encoding='utf-8', dir=report_path.parent, delete_on_close=False
    ) as staging_file:
        yield staging_file
        staging_file.close()
        Path(staging_file.name).replace(report_path)


@contextmanager
def write_report_atomically(report_path: Path) -> Generator[IO[str]]:
    try:
        with stage_report_file(report_path) as staging_file:
            yield staging_file
    except OSError as error:
        raise ReportWriteError(report_path=report_path) from error
