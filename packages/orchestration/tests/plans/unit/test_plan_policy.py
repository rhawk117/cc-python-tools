from typing import TYPE_CHECKING

import msgspec
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.core.exception import (
    DuplicateSliceNameError,
    FileContentionError,
    MissingModuleError,
    UnknownDependencyError,
    UnorderedTestSliceError,
    UnsafeSlicePathError,
)
from worker_orchestration.services.plans.policy import PlanIssue, PlanPolicy
from worker_orchestration.testing.plans import (
    create_plan,
    create_slice,
    ordered_plans,
    slice_names,
    source_paths,
)

if TYPE_CHECKING:
    from worker_orchestration.schemas.plans import PlannedWork, WorkSlice

slice_name_pairs = st.lists(slice_names, min_size=2, max_size=2, unique=True)


def create_test_slice(name: str, module: str) -> WorkSlice:
    test_slice = create_slice(name, [f'tests/unit/test_{name}.py'])
    return msgspec.structs.replace(test_slice, agent='hypothetically', module=module)


def find_issues[IssueT: PlanIssue](plan: PlannedWork, kind: type[IssueT]) -> list[IssueT]:
    issues = PlanPolicy(plan=plan).get_plan_issues()
    return [issue for issue in issues if isinstance(issue, kind)]


class TestPlanPolicy:
    @given(plan=ordered_plans())
    def test_ordered_slices_on_their_own_files_pass(self, *, plan: PlannedWork) -> None:
        assert not PlanPolicy(plan=plan).get_plan_issues()

    @given(names=slice_name_pairs, shared_path=source_paths)
    def test_unordered_slices_sharing_a_file_contend(
        self, *, names: list[str], shared_path: str
    ) -> None:
        plan = create_plan([create_slice(name, [shared_path]) for name in names])
        contended = {issue.path for issue in find_issues(plan, FileContentionError)}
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
            agent='hypothetically',
        )
        plan = create_plan([test_slice])
        reported = {type(issue) for issue in PlanPolicy(plan=plan).get_plan_issues()}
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
        unordered = {issue.source_slice for issue in find_issues(plan, UnorderedTestSliceError)}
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
        plan = create_plan([work_slice])
        dependencies = {issue.dependency for issue in find_issues(plan, UnknownDependencyError)}
        assert dependencies == {missing}

    @given(name=slice_names)
    def test_a_repeated_slice_name_is_reported(self, *, name: str) -> None:
        plan = create_plan([
            create_slice(name, [f'src/{name}.py']),
            create_slice(name, [f'lib/{name}.py']),
        ])
        duplicated = {issue.slice_name for issue in find_issues(plan, DuplicateSliceNameError)}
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
        self, *, plan: PlannedWork, recorded: dict[str, object]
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
        unsafe = {issue.path for issue in find_issues(plan, UnsafeSlicePathError)}
        assert unsafe == {path}
