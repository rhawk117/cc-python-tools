"""What `worker-plan start` saves, so later commands can prove a plan kept behavior.

The baseline holds the working tree, the definitions of the Python files and the output
of each behavior command. A file that does not parse is named in `unparsed`.
"""

from collections.abc import Sequence

from worker_orchestration.schemas.base import FrozenStruct
from worker_orchestration.schemas.snapshot import WorktreeSnapshot


class CommandOutput(FrozenStruct, frozen=True):
    command: str
    exit_code: int
    output: str


class Definition(FrozenStruct, frozen=True):
    path: str
    name: str
    digest: str


class DefinitionSurvey(FrozenStruct, frozen=True):
    definitions: Sequence[Definition] = ()
    unparsed: Sequence[str] = ()


class PlanBaseline(FrozenStruct, frozen=True):
    tree: WorktreeSnapshot
    survey: DefinitionSurvey
    outputs: Sequence[CommandOutput] = ()
