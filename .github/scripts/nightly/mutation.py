"""Report section for the mutation shards: a score per package, the files that could not be
measured, and every survivor with the command that brings it back.

A package needs attention when its score is under the floor or one of its files was not
measured. Survivors alone do not count, because some mutants change nothing a test can see.
"""

from collections import defaultdict
from dataclasses import dataclass
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING

import msgspec
from measurements import FileMeasurement, iter_package_trees

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence
    from pathlib import Path

PROBLEM_CHARACTERS = 400
LISTED_FILES = 5


@dataclass(slots=True, kw_only=True, frozen=True)
class MutationJob:
    result: str
    score_floor: int


@dataclass(slots=True, kw_only=True, frozen=True)
class PackageOutcome:
    name: str
    files: Sequence[FileMeasurement]
    score_floor: int

    @property
    def mutants(self) -> int:
        return sum(item.summary.mutants for item in self.files if item.summary)

    @property
    def killed(self) -> int:
        return sum(item.summary.killed for item in self.files if item.summary)

    @property
    def score(self) -> float:
        return 100 * self.killed / max(self.mutants, 1)

    @property
    def unmeasured(self) -> Sequence[FileMeasurement]:
        return [item for item in self.files if item.summary is None]

    @property
    def is_under_floor(self) -> bool:
        return self.mutants > 0 and self.score < self.score_floor

    @property
    def needs_attention(self) -> bool:
        return self.is_under_floor or bool(self.unmeasured)

    @property
    def rank(self) -> tuple[bool, float]:
        return (not self.needs_attention, self.score)

    @property
    def row(self) -> str:
        mark = ':x:' if self.needs_attention else ':white_check_mark:'
        survived = self.mutants - self.killed
        score = f'{self.score:.1f}%' if self.mutants else 'none'
        cells = (mark, self.name, score, survived, self.mutants)
        joined = ' | '.join(map(str, (*cells, len(self.unmeasured))))
        return f'| {joined} |'


def get_line_number(label: str) -> int:
    return int(label.removeprefix('line ').partition(':')[0])


def render_survivors(measurement: FileMeasurement) -> str:
    if measurement.summary is None or not measurement.summary.survivors:
        return ''
    survivors = sorted(measurement.summary.survivors, key=get_line_number)
    command = ('uv run test-harness mutants --source', measurement.source, *measurement.tests)
    return '\n'.join((
        f'<details><summary><code>{measurement.source}</code>: {len(survivors)}</summary>',
        '',
        '```text',
        *survivors,
        '```',
        '',
        '```sh',
        ' '.join(command),
        '```',
        '',
        '</details>',
    ))


def shorten_problem(measurement: FileMeasurement) -> str:
    return ' '.join(measurement.problem.split())[-PROBLEM_CHARACTERS:].replace('`', "'")


def render_unmeasured(package: PackageOutcome) -> Iterator[str]:
    sources: defaultdict[str, list[str]] = defaultdict(list)
    for item in package.unmeasured:
        sources[shorten_problem(item)].append(item.source)
    for problem, paths in sources.items():
        shown = ', '.join(f'`{path}`' for path in paths[:LISTED_FILES])
        hidden = len(paths) - LISTED_FILES
        rest = f' and {hidden} more' if hidden > 0 else ''
        count = f'{len(paths)} of {len(package.files)} files'
        yield f'- {package.name}, {count}: `{problem}` ({shown}{rest})'


@dataclass(slots=True, kw_only=True, frozen=True)
class MutationOutcome:
    packages: Sequence[PackageOutcome]
    result: str

    @property
    def unmeasured(self) -> Sequence[FileMeasurement]:
        return list(chain.from_iterable(map(attrgetter('unmeasured'), self.packages)))

    @property
    def needs_attention(self) -> bool:
        return self.result != 'success' or any(item.needs_attention for item in self.packages)

    @property
    def fingerprints(self) -> Sequence[str]:
        low = [f'score under floor: {item.name}' for item in self.packages if item.is_under_floor]
        missing = [f'not measured: {item.source}' for item in self.unmeasured]
        if self.needs_attention and not low and not missing:
            return (f'mutation: {self.result}',)
        return list(chain(low, missing))

    @property
    def status(self) -> str:
        mutants = sum(map(attrgetter('mutants'), self.packages))
        killed = sum(map(attrgetter('killed'), self.packages))
        score = f'{killed} of {mutants} mutants killed'
        low = [item.name for item in self.packages if item.is_under_floor]
        notes = [score]
        if low:
            notes.append(f'under the floor: {", ".join(low)}')
        if self.unmeasured:
            notes.append(f'{len(self.unmeasured)} files not measured')
        return ', '.join(notes)

    def render_table(self) -> str:
        return '\n'.join((
            '## Mutation testing',
            '',
            '| | Package | Score | Survived | Mutants | Files not measured |',
            '| --- | --- | ---: | ---: | ---: | ---: |',
            *(item.row for item in self.packages),
        ))

    def iter_sections(self) -> Iterator[str]:
        yield self.render_table()
        if self.unmeasured:
            lines = chain.from_iterable(map(render_unmeasured, self.packages))
            yield '\n'.join(('### Not measured', '', *lines))
        files = chain.from_iterable(map(attrgetter('files'), self.packages))
        if survivors := list(filter(None, map(render_survivors, files))):
            yield '### Survivors\n\nNo test failed when the line was changed as described.'
            yield from survivors


def read_measurements(artifacts: Path) -> Mapping[str, FileMeasurement]:
    decoder = msgspec.json.Decoder(FileMeasurement)
    records = sorted(artifacts.glob('nightly-mutation-*/*.jsonl'))
    lines = chain.from_iterable(path.read_bytes().splitlines() for path in records)
    return {item.source: item for item in map(decoder.decode, lines)}


def load_mutation(job: MutationJob, artifacts: Path, root: Path) -> MutationOutcome:
    measured = read_measurements(artifacts)
    files: defaultdict[str, list[FileMeasurement]] = defaultdict(list)
    for tree in iter_package_trees(root):
        for source in tree.find_sources():
            missing = FileMeasurement(
                package=tree.name,
                source=source.path,
                tests=tree.tests,
                problem='the shard ended before this file, see its job log',
            )
            files[tree.name].append(measured.get(source.path, missing))
    packages = [
        PackageOutcome(name=name, files=items, score_floor=job.score_floor)
        for name, items in files.items()
    ]
    return MutationOutcome(packages=sorted(packages, key=attrgetter('rank')), result=job.result)
