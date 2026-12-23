"""The exit codes and output formats of the orchestration command lines."""

from enum import IntEnum
from typing import Literal

type OutputFormat = Literal['markdown', 'json']


class ExitCode(IntEnum):
    CLEAN = 0
    PROBLEMS = 1
    CANNOT_RUN = 2
