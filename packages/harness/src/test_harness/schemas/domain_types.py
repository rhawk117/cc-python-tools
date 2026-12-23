"""The exit codes and output formats of the test-harness command line."""

from enum import IntEnum
from typing import Literal

type OutputFormat = Literal['text', 'json']


class ExitCode(IntEnum):
    CLEAN = 0
    FINDINGS = 1
    CANNOT_RUN = 2
