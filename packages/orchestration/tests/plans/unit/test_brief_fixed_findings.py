from itertools import pairwise

from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.schemas.findings import Finding
from worker_orchestration.schemas.plans import PlannedWork, WorkSlice
from worker_orchestration.services.plans.briefs import BriefWriter

HEADING = 'Already fixed in these files, keep them fixed'
SLICE_FILES = ('src/pkg/a.py', 'src/pkg/b.py')
OTHER_FILES = ('src/pkg/c.py', 'tests/unit/test_a.py')


def create_fixed_finding(path: str, rule: str, line: int) -> Finding:
    return Finding(
        number=line,
        source='review',
        path=path,
        line=line,
        rule=rule,
        severity='warning',
        message='found',
        verdict='fixed',
    )


def create_findings(paths: tuple[str, ...]) -> st.SearchStrategy[Finding]:
    return st.builds(
        Finding,
        number=st.integers(min_value=1, max_value=99),
        source=st.sampled_from(('review', 'python-idioms')),
        path=st.sampled_from(paths),
        line=st.integers(min_value=1, max_value=99),
        rule=st.sampled_from(('slice', 'slice-prefix')),
        severity=st.sampled_from(('error', 'warning')),
        message=st.sampled_from(('found', 'found again')),
        verdict=st.just('fixed'),
    )


class TestFixedFindings:
    plans = st.just(PlannedWork(goal='Exercise the plan tools.', slices=()))
    findings = st.lists(create_findings(SLICE_FILES + OTHER_FILES), max_size=12)
    outside_findings = st.lists(create_findings(OTHER_FILES), max_size=4)
    work_slices = st.builds(
        WorkSlice,
        name=st.just('add-policy'),
        agent=st.sampled_from(('pip-squeak', 'hypothetically')),
        files=st.lists(st.sampled_from(SLICE_FILES), min_size=1, unique=True),
        behavior=st.just('Do the part.'),
        done_when=st.just('The tests pass.'),
        findings=st.sampled_from(((), ('src/pkg/a.py:1 slice: fix it',))),
    )

    def render_sections(
        self, plan: PlannedWork, work_slice: WorkSlice, findings: list[Finding]
    ) -> list[str]:
        brief_writer = BriefWriter(plan=plan, fixed_findings=findings)
        return brief_writer.render_brief(work_slice).split('\n\n')

    @given(plan=plans, work_slice=work_slices, findings=findings)
    @example(
        plan=PlannedWork(goal='Exercise the plan tools.', slices=()),
        work_slice=WorkSlice(
            name='add-policy',
            agent='pip-squeak',
            files=SLICE_FILES,
            behavior='Do the part.',
            done_when='The tests pass.',
        ),
        findings=[
            create_fixed_finding('src/pkg/b.py', 'slice', 1),
            create_fixed_finding('src/pkg/a.py', 'slice-prefix', 2),
            create_fixed_finding('src/pkg/a.py', 'slice', 9),
            create_fixed_finding('src/pkg/a.py', 'slice', 3),
        ],
    ).via('one item for two lines, a rule that starts another, two files')
    def test_each_fix_in_the_slice_files_is_listed_once_in_order_without_a_line(
        self, *, plan: PlannedWork, work_slice: WorkSlice, findings: list[Finding]
    ) -> None:
        fixes = sorted({
            (item.path, item.rule, item.message)
            for item in findings
            if item.path in work_slice.files
        })
        listed = [f'- {path} {rule}: {message}' for path, rule, message in fixes]
        sections = self.render_sections(plan, work_slice, findings)
        parts = {section for section in sections if section.startswith(HEADING)}
        assert parts == {'\n'.join([f'{HEADING}:', *listed]) for _ in fixes[:1]}

    @given(plan=plans, work_slice=work_slices, findings=outside_findings)
    def test_a_brief_without_a_fix_in_its_files_has_no_such_part(
        self, *, plan: PlannedWork, work_slice: WorkSlice, findings: list[Finding]
    ) -> None:
        sections = self.render_sections(plan, work_slice, findings)
        assert not {section for section in sections if section.startswith(HEADING)}

    @given(plan=plans, work_slice=work_slices)
    def test_the_fixes_follow_the_findings_to_fix(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        findings = [create_fixed_finding(work_slice.files[0], 'slice', 1)]
        sections = self.render_sections(plan, work_slice, findings)
        headings = [section.partition(':')[0] for section in sections]
        order = [
            'Behavior',
            *['Findings to fix' for _ in work_slice.findings],
            HEADING,
            'Done when',
        ]
        assert set(pairwise(order)) <= set(pairwise(headings))


class TestContractWithoutRoot:
    contract_paths = st.from_regex(r'docs/[a-z]{1,8}\.md', fullmatch=True)

    @given(contract=contract_paths, work_slice=TestFixedFindings.work_slices)
    def test_the_contract_file_is_named_as_the_plan_writes_it(
        self, *, contract: str, work_slice: WorkSlice
    ) -> None:
        plan = PlannedWork(goal='Exercise the plan tools.', slices=(), contract_file=contract)
        sections = BriefWriter(plan=plan).render_brief(work_slice).split('\n\n')
        assert f'Contract file: {contract}.' in sections
