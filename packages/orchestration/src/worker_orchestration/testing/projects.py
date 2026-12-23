"""Test support for fix plans: a drawn project of source, test and test-support files.

A project holds how many findings each file has, what each test module imports and which
files were left unpicked, and plans them under its slice limits. Imported by the planning
and grouping tests.
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import msgspec
from hypothesis import strategies as st

from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.services.findings.grouping import SliceLimits
from worker_orchestration.services.findings.module_location import ModuleLocator
from worker_orchestration.services.findings.planning import FixPlanner
from worker_orchestration.testing.findings import create_record

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import Finding, FindingsRecord
    from worker_orchestration.schemas.plans import PlannedWork, WorkSlice

SOURCE_PATHS = (
    'src/pkg/alpha.py',
    'src/pkg/beta.py',
    'src/pkg/gamma.py',
    'src/pkg/a_b.py',
    'src/pkg/a-b.py',
    'src/pkg/a.b.py',
    'src/pkg/a/b.py',
    'src/pkg_x/one.py',
    'src/pkg_x/two.py',
    'src/pkg-x/one.py',
    'src/pkg-x/two.py',
)
TEST_MODULE_PATHS = (
    'tests/unit/test_alpha.py',
    'tests/unit/test_alpha_more.py',
    'tests/integration/test_alpha.py',
    'tests/integration/alpha_test.py',
    'tests/unit/test_beta.py',
    'tests/unit/test_beta_more.py',
)
SUPPORT_PATHS = ('tests/conftest.py', 'tests/unit/conftest.py', 'tests/unit/helpers.py')


@dataclass(slots=True, kw_only=True, frozen=True)
class ImportCase:
    source: str
    module: str | None


ALPHA_IMPORT = ImportCase(source='import pkg.alpha\n', module='src/pkg/alpha.py')
BETA_IMPORT = ImportCase(source='from pkg.beta import load\n', module='src/pkg/beta.py')
NO_IMPORT = ImportCase(source='import os\n', module=None)
TWO_IMPORTS = ImportCase(source='import pkg.alpha\nimport pkg.beta\n', module=None)
BROKEN_SOURCE = ImportCase(source='def test_broken(:\n', module=None)


def create_draft(path: str, line: int) -> FindingDraft:
    return FindingDraft(
        source='review',
        path=path,
        line=line,
        rule='feature-envy',
        severity='warning',
        message=f'<message {line}>',
        matched=f'<matched {line}>' if line % 2 else '',
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class Project:
    finding_counts: dict[str, int]
    imports: dict[str, ImportCase] = field(default_factory=dict)
    unpicked: frozenset[str] = frozenset()
    limits: SliceLimits = field(default_factory=SliceLimits)

    @property
    def test_paths(self) -> frozenset[str]:
        return frozenset(TEST_MODULE_PATHS + SUPPORT_PATHS)

    @property
    def record(self) -> FindingsRecord:
        paths = [path for path, total in self.finding_counts.items() for _ in range(total)]
        drafts = [create_draft(path, line) for line, path in enumerate(paths, start=1)]
        return msgspec.structs.replace(create_record(drafts), test_paths=self.test_paths)

    @property
    def picked(self) -> list[Finding]:
        return [item for item in self.record.findings if item.path not in self.unpicked]

    @property
    def picked_paths(self) -> frozenset[str]:
        return frozenset(item.path for item in self.picked)

    @property
    def picked_modules(self) -> frozenset[str]:
        modules = map(self.find_module, self.picked_paths)
        return frozenset(module for module in modules if module)

    def find_module(self, path: str) -> str | None:
        if path not in TEST_MODULE_PATHS:
            return None

        return self.imports.get(path, NO_IMPORT).module

    def find_tests_of(self, module: str) -> list[str]:
        return sorted(path for path in self.picked_paths if self.find_module(path) == module)

    def plan(self) -> PlannedWork:
        locator = ModuleLocator(
            tracked_paths=self.test_paths.union(SOURCE_PATHS), test_paths=self.test_paths
        )
        planner = FixPlanner(
            record=self.record,
            module_locator=locator,
            test_sources={path: case.source for path, case in self.imports.items()},
            limits=self.limits,
        )
        return planner.create_fix_plan(self.picked)


def find_holder(plan: PlannedWork, path: str) -> WorkSlice | None:
    return next((item for item in plan.slices if path in item.files), None)


projects = st.builds(
    Project,
    finding_counts=st.dictionaries(
        st.sampled_from(SOURCE_PATHS + TEST_MODULE_PATHS + SUPPORT_PATHS),
        st.integers(min_value=1, max_value=6),
        min_size=1,
        max_size=12,
    ),
    imports=st.fixed_dictionaries(
        dict.fromkeys(
            TEST_MODULE_PATHS,
            st.sampled_from((ALPHA_IMPORT, BETA_IMPORT, NO_IMPORT, TWO_IMPORTS, BROKEN_SOURCE)),
        )
    ),
    unpicked=st.frozensets(st.sampled_from(('src/pkg/alpha.py', 'src/pkg/beta.py'))),
    limits=st.builds(
        SliceLimits,
        max_files=st.integers(min_value=1, max_value=5),
        max_findings=st.integers(min_value=1, max_value=20),
    ),
)
two_tests_of_one_module = Project(
    finding_counts={
        'src/pkg/alpha.py': 1,
        'tests/unit/test_alpha.py': 2,
        'tests/unit/test_alpha_more.py': 2,
    },
    imports={
        'tests/unit/test_alpha.py': ALPHA_IMPORT,
        'tests/unit/test_alpha_more.py': ALPHA_IMPORT,
    },
    limits=SliceLimits(max_files=2, max_findings=4),
)
