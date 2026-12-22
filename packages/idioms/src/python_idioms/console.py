"""Standard streams handed to each command, so commands run in-process under test."""

import sys
from dataclasses import dataclass
from typing import Self, TextIO


@dataclass(slots=True, kw_only=True, frozen=True)
class StandardIO:
    stdout: TextIO
    stderr: TextIO

    @classmethod
    def auto(cls) -> Self:
        return cls(stdout=sys.stdout, stderr=sys.stderr)

    def write_output(self, text: str) -> None:
        self.stdout.write(text)

    def write_line(self, text: str) -> None:
        self.stdout.write(f'{text}\n')

    def write_error(self, text: str) -> None:
        self.stderr.write(f'{text}\n')
