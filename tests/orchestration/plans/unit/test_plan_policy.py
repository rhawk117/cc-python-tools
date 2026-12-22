from typing import TYPE_CHECKING

import msgspec
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.plans.policy import (
    DuplicateSliceNameError,
    FileContentionError,
    MissingModuleError,
    PlanPolicy,
    UnknownDependencyError,
    UnorderedTestSliceError,
    UnsafeSlicePathError,
)

from tests.orchestration.support.plans import (
    create_plan,
    create_slice,
    ordered_plans,
    slice_names,
    source_paths,
)

if TYPE_CHECKING:
    from worker_orchestration.plans.domain import WorkPlan, WorkSlice

slice_name_pairs = st.lists(slice_names, min_size=2, max_size=2, unique=True)


def create_test_slice(name: str, module: str) -> WorkSlice:
    test_slice = create_slice(name, [f'tests/unit/test_{name}.py'])
    return msgspec.structs.replace(test_slice, agent='property-test-writer', module=module)


class TestPlanPolicy:
    @given(plan=ordered_plans())
    def test_ordered_slices_on_their_own_files_pass(self, *, plan: WorkPlan) -> None:
        assert not PlanPolicy(plan=plan).get_plan_issues()

    @given(names=slice_name_pairs, shared_path=source_paths)
    def test_unordered_slices_sharing_a_file_contend(
        self, *, names: list[str], shared_path: str
    ) -> None:
        plan = create_plan([create_slice(name, [shared_path]) for name in names])
        issues = PlanPolicy(plan=plan).get_plan_issues()
        contended = {issue.path for issue in issues if isinstance(issue, FileContentionError)}
        assert contended == {shared_path}

    @given(names=slice_name_pairs, shared_path=source_paths)
    def test_ordering_slices_that_share_a_file_clears_contention(
        self, *, names: list[str], shared_path: str
    ) -> None:
        [first, second] = names
        first_slice = create_slice(first, [shared_path])
        second_slice = msgspec.structs.replace(create_slice(second, [shared_path]), after=(first,))
        plan = create_plan([first_slice, second_slice])
        assert not PlanPolicy(plan=plan).get_plan_issues()

    @given(name=slice_names)
    def test_a_test_slice_without_a_module_is_reported(self, *, name: str) -> None:
        test_slice = msgspec.structs.replace(
            create_slice(name, [f'tests/unit/test_{name}.py']),
            agent='property-test-writer',
        )
        issues = PlanPolicy(plan=create_plan([test_slice])).get_plan_issues()
        reported = {type(issue) for issue in issues}
        assert reported == {MissingModuleError}

    @given(names=slice_name_pairs, module=source_paths)
    def test_a_test_slice_must_follow_the_slice_changing_its_module(
        self, *, names: list[str], module: str
    ) -> None:
        [source_name, test_name] = names
        plan = create_plan([
            create_slice(source_name, [module]),
            create_test_slice(test_name, module),
        ])
        issues = PlanPolicy(plan=plan).get_plan_issues()
        unordered = {
            issue.source_slice for issue in issues if isinstance(issue, UnorderedTestSliceError)
        }
        assert unordered == {source_name}

    @given(names=slice_name_pairs, module=source_paths)
    def test_a_test_slice_after_its_module_slice_passes(
        self, *, names: list[str], module: str
    ) -> None:
        [source_name, test_name] = names
        test_slice = msgspec.structs.replace(
            create_test_slice(test_name, module), after=(source_name,)
        )
        plan = create_plan([create_slice(source_name, [module]), test_slice])
        assert not PlanPolicy(plan=plan).get_plan_issues()

    @given(names=slice_name_pairs)
    def test_an_unknown_dependency_is_reported(self, *, names: list[str]) -> None:
        [name, missing] = names
        work_slice = msgspec.structs.replace(
            create_slice(name, [f'src/{name}.py']), after=(missing,)
        )
        issues = PlanPolicy(plan=create_plan([work_slice])).get_plan_issues()
        dependencies = {
            issue.dependency for issue in issues if isinstance(issue, UnknownDependencyError)
        }
        assert dependencies == {missing}

    @given(name=slice_names)
    def test_a_repeated_slice_name_is_reported(self, *, name: str) -> None:
        plan = create_plan([
            create_slice(name, [f'src/{name}.py']),
            create_slice(name, [f'lib/{name}.py']),
        ])
        issues = PlanPolicy(plan=plan).get_plan_issues()
        duplicated = {
            issue.slice_name for issue in issues if isinstance(issue, DuplicateSliceNameError)
        }
        assert duplicated == {name}


class TestPlanWarnings:
    recorded_keys = st.fixed_dictionaries(
        {},
        optional={
            'conventions': st.just('project'),
            'check_commands': st.just(('uv run pytest -q',)),
            'stages': st.just(('build',)),
        },
    )

    @given(plan=ordered_plans(), recorded=recorded_keys)
    def test_each_key_the_plan_lacks_is_named(
        self, *, plan: WorkPlan, recorded: dict[str, object]
    ) -> None:
        policy = PlanPolicy(plan=msgspec.structs.replace(plan, **recorded))
        named = {warning.split()[-2] for warning in policy.get_plan_warnings()}
        assert named == {'conventions', 'check_commands', 'stages'} - recorded.keys()


unsafe_paths = st.sampled_from((
    './src/a.py',
    '/srv/a.py',
    '../../etc/passwd',
    'src//a.py',
))


class TestSlicePaths:
    @given(name=slice_names, path=unsafe_paths)
    def test_a_path_outside_repository_form_is_reported(self, *, name: str, path: str) -> None:
        plan = create_plan([create_slice(name, [path])])
        issues = PlanPolicy(plan=plan).get_plan_issues()
        unsafe = {issue.path for issue in issues if isinstance(issue, UnsafeSlicePathError)}
        assert unsafe == {path}
