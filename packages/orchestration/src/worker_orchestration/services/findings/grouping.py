"""Which files share a fix slice, and what each slice is called.

Source files group by their folder and test files by the module they test; a test file
with no single module stays alone. A group fills slices in path order up to the limits,
and a file is never split, so a file above the findings limit is a slice of its own.
A slice of one file is named after the file, a larger one after its folder or module,
and a name that is already taken gets a number.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from itertools import chain, count
from operator import attrgetter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from worker_orchestration.schemas.findings import Finding
    from worker_orchestration.schemas.plans import AgentName

type GroupKind = Literal['folder', 'module', 'file']


def name_fix_slice(path: str) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', path.lower()).strip('-')
    return f'fix-{slug or "root"}'


@dataclass(slots=True, kw_only=True, frozen=True)
class GroupKey:
    kind: GroupKind
    anchor: str


@dataclass(slots=True, kw_only=True, frozen=True)
class RoutedFile:
    path: str
    findings: Sequence[Finding]
    agent: AgentName
    is_test: bool
    module: str | None = None

    @property
    def group_key(self) -> GroupKey:
        if not self.is_test:
            return GroupKey(kind='folder', anchor=PurePosixPath(self.path).parent.as_posix())

        if self.module:
            return GroupKey(kind='module', anchor=self.module)

        return GroupKey(kind='file', anchor=self.path)


@dataclass(slots=True, kw_only=True, frozen=True)
class FileSlice:
    files: Sequence[RoutedFile]

    @property
    def paths(self) -> Sequence[str]:
        return tuple(map(attrgetter('path'), self.files))

    @property
    def findings(self) -> Sequence[Finding]:
        return tuple(chain.from_iterable(map(attrgetter('findings'), self.files)))

    @property
    def agent(self) -> AgentName:
        return self.files[0].agent

    @property
    def module(self) -> str | None:
        return self.files[0].module

    @property
    def has_several_files(self) -> bool:
        return len(self.files) > 1

    @property
    def preferred_name(self) -> str:
        if self.has_several_files:
            return name_fix_slice(self.files[0].group_key.anchor)

        return name_fix_slice(self.files[0].path)


@dataclass(slots=True, kw_only=True, frozen=True)
class NamedSlice:
    name: str
    file_slice: FileSlice


def claim_name(preferred_name: str, taken_names: set[str]) -> str:
    numbered_names = (f'{preferred_name}-{number}' for number in count(2))
    candidates = chain([preferred_name], numbered_names)
    name = next(candidate for candidate in candidates if candidate not in taken_names)
    taken_names.add(name)
    return name


def name_slices(file_slices: Iterable[FileSlice]) -> Sequence[NamedSlice]:
    taken_names: set[str] = set()
    single_files_first = sorted(file_slices, key=attrgetter('has_several_files'))
    named_slices = [
        NamedSlice(
            name=claim_name(file_slice.preferred_name, taken_names),
            file_slice=file_slice,
        )
        for file_slice in single_files_first
    ]
    return sorted(named_slices, key=attrgetter('file_slice.paths'))


@dataclass(slots=True, kw_only=True, frozen=True)
class SliceLimits:
    max_files: int = 5
    max_findings: int = 20


@dataclass(slots=True, kw_only=True, frozen=True)
class SliceFiller:
    limits: SliceLimits

    def has_room(self, files: Sequence[RoutedFile], routed_file: RoutedFile) -> bool:
        finding_count = sum(len(item.findings) for item in chain(files, [routed_file]))
        return len(files) < self.limits.max_files and finding_count <= self.limits.max_findings

    def fill_slices(self, group: Sequence[RoutedFile]) -> Sequence[FileSlice]:
        filled: list[list[RoutedFile]] = []
        for routed_file in group:
            if not filled or not self.has_room(filled[-1], routed_file):
                filled.append([])

            filled[-1].append(routed_file)
        return [FileSlice(files=tuple(files)) for files in filled]

    def group_files(self, routed_files: Iterable[RoutedFile]) -> Sequence[NamedSlice]:
        groups: defaultdict[GroupKey, list[RoutedFile]] = defaultdict(list)
        for routed_file in sorted(routed_files, key=attrgetter('path')):
            groups[routed_file.group_key].append(routed_file)
        file_slices = chain.from_iterable(map(self.fill_slices, groups.values()))
        return name_slices(file_slices)
