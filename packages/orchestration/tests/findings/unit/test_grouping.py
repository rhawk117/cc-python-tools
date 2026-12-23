from collections import defaultdict
from dataclasses import dataclass, replace
from itertools import chain, pairwise
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.services.findings.grouping import (
    RoutedFile,
    SliceFiller,
    SliceLimits,
)
from worker_orchestration.testing.findings import create_record
from worker_orchestration.testing.projects import (
    SOURCE_PATHS,
    Project,
    create_draft,
    find_holder,
    projects,
    two_tests_of_one_module,
)

if TYPE_CHECKING:
    from worker_orchestration.services.findings.grouping import NamedSlice

colliding_names = Project(
    finding_counts=dict.fromkeys(SOURCE_PATHS, 1),
    limits=SliceLimits(max_files=2),
)


@dataclass(slots=True, kw_only=True, frozen=True)
class NameCase:
    path: str
    sibling: str
    file_name: str
    folder_name: str


NAME_CASES = (
    NameCase(
        path='src/pkg/alpha.py',
        sibling='src/pkg/beta.py',
        file_name='fix-src-pkg-alpha-py',
        folder_name='fix-src-pkg',
    ),
    NameCase(
        path='src/Pkg_X/Load_Data.py',
        sibling='src/Pkg_X/beta.py',
        file_name='fix-src-pkg-x-load-data-py',
        folder_name='fix-src-pkg-x',
    ),
    NameCase(
        path='.github/scripts/check.py',
        sibling='.github/scripts/label.py',
        file_name='fix-github-scripts-check-py',
        folder_name='fix-github-scripts',
    ),
    NameCase(
        path='src/_vendor_/__init__.py',
        sibling='src/_vendor_/beta.py',
        file_name='fix-src-vendor-init-py',
        folder_name='fix-src-vendor',
    ),
    NameCase(path='setup.py', sibling='tasks.py', file_name='fix-setup-py', folder_name='fix-root'),
)
FOLDERS = ('.', 'src/pkg', 'src/pkg/a', 'src/pkg_x', 'src/pkg-x')
FILE_NAMES = ('alpha.py', 'beta.py', 'gamma.py')
SAME_SLUG_PATHS = ('src/a-b.py', 'src/a.b.py', 'src/a/b.py', 'src/a_b.py')


def create_file(path: str, *, module: str | None = None, is_test: bool = False) -> RoutedFile:
    findings = tuple(create_record([create_draft(path, 1)]).findings)
    return RoutedFile(
        path=path, findings=findings, agent='pip-squeak', is_test=is_test, module=module
    )


def group_files(*files: RoutedFile, limits: SliceLimits) -> list[NamedSlice]:
    return list(SliceFiller(limits=limits).group_files(files))


class TestSliceGrouping:
    @given(
        drawn=st.sets(st.tuples(st.sampled_from(FOLDERS), st.sampled_from(FILE_NAMES)), min_size=1)
    )
    @example(drawn={('src/pkg', 'alpha.py'), ('src/pkg/a', 'alpha.py')}).via('nested folder')
    def test_source_files_share_a_slice_exactly_when_they_share_a_folder(
        self, *, drawn: set[tuple[str, str]]
    ) -> None:
        folders = defaultdict(set)
        for folder, name in drawn:
            path = PurePosixPath(folder).joinpath(name).as_posix()
            folders[folder].add(path)
        files = map(create_file, chain.from_iterable(folders.values()))
        slices = group_files(*files, limits=SliceLimits(max_files=20, max_findings=200))
        grouped = {frozenset(item.file_slice.paths) for item in slices}
        assert grouped == set(map(frozenset, folders.values()))

    @given(project=projects)
    @example(
        project=Project(finding_counts={'src/pkg/alpha.py': 3}, limits=SliceLimits(max_findings=2))
    ).via('one file above the findings limit')
    def test_only_a_single_file_exceeds_the_findings_limit(self, *, project: Project) -> None:
        plan = project.plan()
        overfull = {
            item.name
            for item in plan.slices
            if len(item.findings) > project.limits.max_findings and len(item.files) > 1
        }
        assert not overfull

    @given(project=projects)
    @example(project=colliding_names).via('a folder with more files than a slice takes')
    def test_no_slice_exceeds_the_file_limit(self, *, project: Project) -> None:
        plan = project.plan()
        oversized = {
            item.name for item in plan.slices if len(item.files) > project.limits.max_files
        }
        assert not oversized

    @given(project=projects)
    @example(project=replace(colliding_names, limits=SliceLimits(max_files=1))).via(
        'paths that differ only in punctuation'
    )
    def test_slice_names_are_unique(self, *, project: Project) -> None:
        plan = project.plan()
        assert len(plan.slice_names) == len(plan.slices)

    @given(project=projects)
    @example(project=two_tests_of_one_module).via('group exactly at both limits')
    def test_tests_of_one_module_share_a_slice_while_they_fit(self, *, project: Project) -> None:
        plan = project.plan()
        split = set()
        for module in project.picked_modules:
            group = project.find_tests_of(module)
            total = sum(map(project.finding_counts.__getitem__, group))
            fits = len(group) <= project.limits.max_files and total <= project.limits.max_findings
            holders = {holder.name for path in group if (holder := find_holder(plan, path))}
            if fits and len(holders) != 1:
                split.add(module)
        assert not split

    @given(project=projects)
    @example(project=replace(two_tests_of_one_module, limits=SliceLimits(max_findings=3))).via(
        'group one finding above the limit'
    )
    def test_tests_of_one_module_fill_slices_in_path_order(self, *, project: Project) -> None:
        plan = project.plan()
        disordered = set()
        for module in project.picked_modules:
            group = project.find_tests_of(module)
            runs = sorted(
                tuple(item.files) for item in plan.slices if set(item.files).intersection(group)
            )
            if list(chain.from_iterable(runs)) != group:
                disordered.add(module)
        assert not disordered

    @given(project=projects)
    def test_a_test_file_with_no_module_stays_alone(self, *, project: Project) -> None:
        plan = project.plan()
        joined = {
            path
            for item in plan.slices
            for path in item.files
            if path in project.test_paths
            and project.find_module(path) is None
            and len(item.files) > 1
        }
        assert not joined


class TestSliceNames:
    @given(case=st.sampled_from(NAME_CASES))
    def test_a_slice_of_one_file_is_named_after_the_file(self, *, case: NameCase) -> None:
        [named] = group_files(create_file(case.path), limits=SliceLimits())
        assert named.name == case.file_name

    @given(case=st.sampled_from(NAME_CASES))
    def test_a_slice_of_several_source_files_is_named_after_the_folder(
        self, *, case: NameCase
    ) -> None:
        files = (create_file(case.path), create_file(case.sibling))
        [named] = group_files(*files, limits=SliceLimits())
        assert named.name == case.folder_name

    @given(case=st.sampled_from(NAME_CASES))
    def test_a_slice_of_several_tests_is_named_after_their_module(self, *, case: NameCase) -> None:
        files = (
            create_file(path, module=case.path, is_test=True)
            for path in ('tests/unit/test_one.py', 'tests/unit/test_two.py')
        )
        [named] = group_files(*files, limits=SliceLimits())
        assert named.name == case.file_name

    @given(paths=st.sets(st.sampled_from(SAME_SLUG_PATHS), min_size=1))
    @example(paths=set(SAME_SLUG_PATHS)).via('four files with one slug')
    def test_a_taken_name_gets_the_next_number_from_two(self, *, paths: set[str]) -> None:
        slices = group_files(*map(create_file, paths), limits=SliceLimits(max_files=1))
        numbered = {f'fix-src-a-b-py-{number}' for number in range(2, len(paths) + 1)}
        assert {item.name for item in slices} == {'fix-src-a-b-py'} | numbered

    @given(size=st.integers(min_value=2, max_value=5))
    def test_a_slice_of_one_file_claims_a_name_before_a_folder_slice(self, *, size: int) -> None:
        in_folder = tuple(f'src-a-py/{number}.py' for number in range(size))
        files = map(create_file, (*in_folder, 'src/a.py'))
        slices = group_files(*files, limits=SliceLimits())
        named = {tuple(item.file_slice.paths): item.name for item in slices}
        assert named == {('src/a.py',): 'fix-src-a-py', in_folder: 'fix-src-a-py-2'}

    @given(project=projects)
    @example(project=replace(colliding_names, limits=SliceLimits(max_files=2))).via(
        'single files named ahead of earlier folder slices'
    )
    def test_slices_are_listed_in_path_order(self, *, project: Project) -> None:
        listed = [tuple(item.files) for item in project.plan().slices]
        misordered = {pair for pair in pairwise(listed) if pair[0] > pair[1]}
        assert not misordered


class TestSliceLimits:
    def test_a_slice_takes_five_files_and_twenty_findings_by_default(self) -> None:
        limits = SliceLimits()
        assert limits == SliceLimits(max_files=5, max_findings=20)
