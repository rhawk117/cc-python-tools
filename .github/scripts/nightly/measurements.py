"""Source files worth mutating, the tests that cover them, and the record of each result.

A package's files are measured against that package's own tests, end-to-end tests excluded.
Files are ordered by mutant count, so dealing them out in turn gives shards of equal size.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import islice
from operator import attrgetter
from typing import TYPE_CHECKING

import msgspec
from test_harness.services.value.mutation import MutantGenerator

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

MUTATION_TIERS = frozenset({'unit', 'integration', 'smoke'})


class MutationSummary(msgspec.Struct, frozen=True, kw_only=True):
    mutants: int
    killed: int
    timed_out: int
    survivors: Sequence[str]


class FileMeasurement(msgspec.Struct, frozen=True, kw_only=True):
    package: str
    source: str
    tests: Sequence[str]
    summary: MutationSummary | None = None
    problem: str = ''


@dataclass(slots=True, kw_only=True, frozen=True)
class SourceFile:
    package: str
    path: str
    mutants: int


@dataclass(slots=True, kw_only=True, frozen=True)
class PackageTree:
    root: Path
    name: str

    @property
    def folder(self) -> Path:
        return self.root.joinpath('packages', self.name)

    @property
    def tests(self) -> Sequence[str]:
        tiers = self.folder.joinpath('tests').glob('*/*/')
        named = (tier for tier in tiers if tier.name in MUTATION_TIERS)
        return sorted(map(self.relative_path, named))

    def relative_path(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def describe_source(self, path: Path) -> SourceFile:
        generator = MutantGenerator(source=path.read_text(encoding='utf-8'))
        mutants = sum(1 for _ in generator.iter_mutants())
        return SourceFile(package=self.name, path=self.relative_path(path), mutants=mutants)

    def find_sources(self) -> Sequence[SourceFile]:
        modules = sorted(self.folder.joinpath('src').rglob('*.py'))
        runtime = (path for path in modules if 'testing' not in path.parts)
        measurable = filter(attrgetter('mutants'), map(self.describe_source, runtime))
        return sorted(measurable, key=attrgetter('mutants'), reverse=True)

    def deal_shard(self, shard: int, shards: int) -> Sequence[SourceFile]:
        return list(islice(self.find_sources(), shard - 1, None, shards))


def iter_package_trees(root: Path) -> Iterator[PackageTree]:
    folders = sorted(root.joinpath('packages').glob('*/pyproject.toml'))
    return (PackageTree(root=root, name=manifest.parent.name) for manifest in folders)
