"""Template: tunables as data with an owner.

Copy the shape: a frozen options class with defaults, derived values as properties,
named presets as classmethods, changed copies through copy.replace, and functions
that take `options: X | None = None` and fall back to `X()`.
"""

import copy
from dataclasses import dataclass
from typing import Self


@dataclass(slots=True, kw_only=True, frozen=True)
class RetryOptions:
    attempts: int = 3
    first_delay_seconds: float = 0.2
    backoff_factor: float = 2.0

    @property
    def delays_seconds(self) -> list[float]:
        return [
            self.first_delay_seconds * self.backoff_factor**attempt
            for attempt in range(self.attempts)
        ]

    @classmethod
    def for_tests(cls) -> Self:
        return cls(attempts=1, first_delay_seconds=0.0)


def describe_retry_plan(options: RetryOptions | None = None) -> str:
    options = options or RetryOptions()
    delays = ', '.join(f'{delay:.2f}s' for delay in options.delays_seconds)
    return f'{options.attempts} attempts, waiting {delays}'


def create_patient_options(options: RetryOptions) -> RetryOptions:
    return copy.replace(options, attempts=options.attempts * 2)
