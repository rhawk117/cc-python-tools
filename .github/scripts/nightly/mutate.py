"""Measures one shard of a package's source files with test-harness mutants.

Each file's record is appended as soon as it is measured, so a shard that runs out of time
still reports what it finished. Survivors are results, not errors: the exit code is 1 only
when a file could not be measured.
"""

import argparse
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import msgspec
from measurements import FileMeasurement, MutationSummary, PackageTree

if TYPE_CHECKING:
    from collections.abc import Sequence

    from measurements import SourceFile


@dataclass(slots=True, kw_only=True, frozen=True)
class ShardRunner:
    tree: PackageTree
    output: Path

    def command(self, source: SourceFile) -> Sequence[str]:
        return (
            sys.executable,
            '-m',
            'test_harness',
            'mutants',
            '--format',
            'json',
            '--source',
            source.path,
            *self.tree.tests,
        )

    def measure(self, source: SourceFile) -> FileMeasurement:
        completed = subprocess.run(  # noqa: S603 - argv is built from this repository's own paths
            self.command(source), cwd=self.tree.root, capture_output=True, text=True, check=False
        )
        measurement = FileMeasurement(
            package=source.package, source=source.path, tests=self.tree.tests
        )
        if completed.returncode:
            problem = completed.stderr.strip() or f'test-harness exited {completed.returncode}'
            return msgspec.structs.replace(measurement, problem=problem)
        summary = msgspec.json.decode(completed.stdout, type=MutationSummary)
        return msgspec.structs.replace(measurement, summary=summary)

    def record(self, measurement: FileMeasurement) -> None:
        with self.output.open('ab') as records:
            records.write(msgspec.json.encode(measurement) + b'\n')

    def run(self, sources: Sequence[SourceFile]) -> Sequence[FileMeasurement]:
        measurements: list[FileMeasurement] = []
        for source in sources:
            sys.stdout.write(f'{source.path}: {source.mutants} mutants\n')
            sys.stdout.flush()
            measurement = self.measure(source)
            self.record(measurement)
            sys.stdout.write(f'{describe_measurement(measurement)}\n')
            measurements.append(measurement)
        return measurements


def describe_measurement(measurement: FileMeasurement) -> str:
    if measurement.summary is None:
        return f'  not measured: {measurement.problem}'
    summary = measurement.summary
    survivors = ''.join(f'\n  survived {label}' for label in summary.survivors)
    return f'  killed {summary.killed} of {summary.mutants}{survivors}'


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='mutate',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--package', required=True, help='folder name under packages/')
    parser.add_argument('--shard', type=int, default=1, help='which shard, counted from 1')
    parser.add_argument('--shards', type=int, default=1)
    parser.add_argument('--output', type=Path, required=True, help='JSON Lines file to append to')
    return parser


def main() -> int:
    arguments = create_parser().parse_args()
    tree = PackageTree(root=Path.cwd(), name=arguments.package)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    runner = ShardRunner(tree=tree, output=arguments.output)
    measurements = runner.run(tree.deal_shard(arguments.shard, arguments.shards))
    return int(any(measurement.summary is None for measurement in measurements))


if __name__ == '__main__':
    raise SystemExit(main())
