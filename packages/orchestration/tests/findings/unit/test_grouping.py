from dataclasses import replace
from itertools import chain

from hypothesis import example, given
from worker_orchestration.services.findings.planning import SliceLimits
from worker_orchestration.testing.projects import (
    SOURCE_PATHS,
    Project,
    find_holder,
    projects,
    two_tests_of_one_module,
)

colliding_names = Project(
    finding_counts=dict.fromkeys(SOURCE_PATHS, 1),
    limits=SliceLimits(max_files=2),
)


class TestSliceGrouping:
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
