"""Sizes that decide when the suite audit reports a candidate and how large a slice is."""

from dataclasses import dataclass


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteOptions:
    example_cluster_size: int = 3
    state_machine_size: int = 2
    deletion_batch_size: int = 12
