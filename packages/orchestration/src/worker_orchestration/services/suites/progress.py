"""Where an upgrade run stands and what comes next, for a session that lost its context."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from worker_orchestration.schemas.upgrade import UpgradeState


@dataclass(slots=True, kw_only=True, frozen=True)
class RunStep:
    name: str
    is_done: bool
    action: str


@dataclass(slots=True, kw_only=True, frozen=True)
class UpgradeProgress:
    state: UpgradeState | None
    is_scanned: bool

    def list_steps(self) -> list[RunStep]:
        state = self.state
        if state is None:
            return [RunStep(name='preflight', is_done=False, action='suite-audit preflight')]

        waiting = len(state.waiting_readers)
        return [
            RunStep(name='preflight', is_done=True, action=''),
            RunStep(name='scan', is_done=self.is_scanned, action='suite-audit scan'),
            RunStep(
                name='readers',
                is_done=state.readers is not None and not waiting,
                action=f'suite-audit triage, {waiting} reader(s) not answered',
            ),
            RunStep(
                name='plan',
                is_done=state.planned,
                action=(
                    'suite-audit report, suite-audit measure, ask the user what to change, then '
                    'suite-audit plan --pick EXPR'
                ),
            ),
            RunStep(
                name='approval',
                is_done=state.approved,
                action=(
                    'write every FILL IN of plan.yaml, show the user the plan, then '
                    'suite-audit approve'
                ),
            ),
            RunStep(
                name='compare',
                is_done=state.compared,
                action='dispatch the slices still missing from git log, then suite-audit compare',
            ),
        ]

    def render(self) -> str:
        steps = self.list_steps()
        lines = [f'{"done" if step.is_done else "open"}: {step.name}' for step in steps]
        upcoming = next((step.action for step in steps if not step.is_done), 'report to the user')
        return '\n'.join([*lines, f'next: {upcoming}'])
