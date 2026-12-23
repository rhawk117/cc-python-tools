"""The prompt each worker agent receives for one slice.

A worker sees only its brief, so the brief carries everything the slice needs: the goal
it serves, the files it may change, the behavior, what to reuse, the findings to fix,
the check that proves it is done, and where the plugin's tools live, so the worker never
searches for them. Empty sections are left out.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from worker_orchestration.schemas.plans import PlannedWork, WorkSlice


def describe_list(heading: str, items: Sequence[str]) -> str:
    if not items:
        return ''

    listed = ''.join(f'\n- {item}' for item in items)
    return f'{heading}:{listed}'


@dataclass(slots=True, kw_only=True, frozen=True)
class BriefWriter:
    plan: PlannedWork
    tools_folder: Path | None = None

    def describe_tools(self) -> str:
        if self.tools_folder is None:
            return ''

        return f'Plugin tools: {self.tools_folder} (idiom-check, test-harness).'

    def describe_conventions(self) -> str:
        if self.plan.conventions is None:
            return 'Conventions: no choice recorded.'

        return f'Conventions: {self.plan.conventions}.'

    def describe_stages(self) -> str:
        if not self.plan.stages:
            return ''

        stages = ', '.join(self.plan.stages)
        return f'Agreed stages: {stages}.'

    def describe_contract(self) -> str:
        if self.plan.contract_file is None:
            return ''

        return f'Contract file: {self.plan.contract_file}.'

    def describe_plan_choices(self) -> list[str]:
        return [
            self.describe_conventions(),
            describe_list('Check commands', self.plan.check_commands),
            describe_list(
                'Repository tests, run these as well, whatever files changed',
                self.plan.repository_tests,
            ),
            self.describe_stages(),
            self.describe_contract(),
        ]

    def describe_shared_sections(self, work_slice: WorkSlice) -> list[str]:
        return [
            *self.describe_plan_choices(),
            f'Behavior: {work_slice.behavior}',
            describe_list('Reuse', work_slice.reuse),
            describe_list('Findings to fix', work_slice.findings),
            f'Done when: {work_slice.done_when}',
            self.describe_tools(),
        ]

    def render_implementation_brief(self, work_slice: WorkSlice) -> str:
        files = ', '.join(work_slice.files)
        behavior_commands = describe_list(
            'Behavior commands, their output must not change', self.plan.behavior_commands
        )
        return '\n\n'.join(
            filter(
                None,
                [
                    f'Part of: {self.plan.goal}',
                    f'Files: {files}. Change only these and new files named here.',
                    *self.describe_shared_sections(work_slice),
                    behavior_commands,
                ],
            )
        )

    def render_test_brief(self, work_slice: WorkSlice) -> str:
        tests = ', '.join(work_slice.tests) or 'none yet'
        module = work_slice.module or 'not named'
        files = ', '.join(work_slice.files)
        return '\n\n'.join(
            filter(
                None,
                [
                    f'Part of: {self.plan.goal}',
                    f'Module: {module}. Existing tests: {tests}.',
                    f'Test files you may change or create: {files}.',
                    *self.describe_shared_sections(work_slice),
                ],
            )
        )

    def render_brief(self, work_slice: WorkSlice) -> str:
        if work_slice.writes_tests:
            return self.render_test_brief(work_slice)

        return self.render_implementation_brief(work_slice)
