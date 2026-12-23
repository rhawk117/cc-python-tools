"""Project settings read from .property-tests.yaml at the repository root.

A missing file means every default applies; unknown keys are rejected, so a typo fails
loudly.
"""

from typing import TYPE_CHECKING, Annotated

import msgspec
from python_agent_tools_core.services.gitignore import DEFAULT_IGNORE_PATTERNS
from python_idioms.schemas.rules import Severity

from test_harness.core.exception import InvalidConfigError
from test_harness.schemas.base import FrozenStruct

if TYPE_CHECKING:
    from pathlib import Path, PurePath

CommandLine = Annotated[tuple[str, ...], msgspec.Meta(min_length=1)]


class SuitePaths(FrozenStruct, frozen=True):
    include: tuple[str, ...] = ('tests/**/*.py', '**/test_*.py', '**/conftest.py')
    prune: tuple[str, ...] = DEFAULT_IGNORE_PATTERNS

    def matches(self, relative: PurePath) -> bool:
        return any(map(relative.full_match, self.include))


class RuleOverrides(FrozenStruct, frozen=True):
    disable: frozenset[str] = frozenset()
    # MIGRATE:: severity to frozendict on Python 3.15 once msgspec decodes it
    severity: dict[str, Severity] = msgspec.field(default_factory=dict)


class MutationSettings(FrozenStruct, frozen=True):
    command: CommandLine = ('uv', 'run', 'pytest')
    hypothesis_profile: str | None = None
    timeout_seconds: float = 120.0


class ProjectConfig(FrozenStruct, frozen=True):
    tests: SuitePaths = msgspec.field(default_factory=SuitePaths)
    tiers: tuple[str, ...] = ()
    tier_exempt: tuple[str, ...] = ()
    testkit_packages: tuple[str, ...] = ()
    required_profiles: tuple[str, ...] = ()
    rules: RuleOverrides = msgspec.field(default_factory=RuleOverrides)
    mutation: MutationSettings = msgspec.field(default_factory=MutationSettings)


def load_project_config(root: Path, path: Path | None = None) -> ProjectConfig | InvalidConfigError:
    config_path = path or root.joinpath('.property-tests.yaml')
    if not config_path.is_file():
        return ProjectConfig()
    try:
        return msgspec.yaml.decode(config_path.read_bytes(), type=ProjectConfig)
    except msgspec.DecodeError as error:
        return InvalidConfigError(path=config_path, reason=str(error))
