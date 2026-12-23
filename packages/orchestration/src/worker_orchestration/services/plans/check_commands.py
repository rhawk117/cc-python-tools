"""The check command for each tool a uv project names, and the kinds it has no tool for."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from python_agent_tools_core.services.toolchain import Toolchain

CHECK_COMMANDS = MappingProxyType({
    ('formatter', 'ruff'): 'uv run ruff format --check',
    ('formatter', 'black'): 'uv run black --check .',
    ('formatter', 'yapf'): 'uv run yapf --diff --recursive .',
    ('formatter', 'autopep8'): 'uv run autopep8 --diff --recursive .',
    ('linter', 'ruff'): 'uv run ruff check',
    ('linter', 'flake8'): 'uv run flake8 .',
    ('linter', 'pylint'): 'uv run pylint .',
    ('type checker', 'ty'): 'uv run ty check',
    ('type checker', 'mypy'): 'uv run mypy .',
    ('type checker', 'pyright'): 'uv run pyright',
    ('type checker', 'basedpyright'): 'uv run basedpyright',
    ('test runner', 'pytest'): 'uv run pytest -q',
})


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectChecks:
    toolchain: Toolchain

    @property
    def kinds(self) -> tuple[tuple[str, tuple[str, ...]], ...]:
        return (
            ('formatter', self.toolchain.formatters),
            ('linter', self.toolchain.linters),
            ('type checker', self.toolchain.type_checkers),
            ('test runner', self.toolchain.test_runners),
        )

    @property
    def missing_kinds(self) -> tuple[str, ...]:
        return tuple(kind for kind, tools in self.kinds if not tools)

    @property
    def check_commands(self) -> tuple[str, ...]:
        return tuple(CHECK_COMMANDS[(kind, tool)] for kind, tools in self.kinds for tool in tools)


def describe_project(checks: ProjectChecks) -> str:
    lines = ['uv project']
    lines.extend(f'{kind}: {", ".join(tools)}' for kind, tools in checks.kinds if tools)
    lines.extend(['', 'check commands:'])
    lines.extend(f'  {command}' for command in checks.check_commands)
    lines.append(f'missing: {", ".join(checks.missing_kinds) or "none"}')
    return '\n'.join(lines)
