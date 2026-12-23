"""Resolve the per-call dependencies of the tools: the declared project and the call stack."""

import os
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import Resolve
from python_agent_tools_core.core.exception import PythonAgentToolsError
from python_agent_tools_core.services.project import PROJECT_ROOT_VARIABLE
from python_agent_tools_core.services.project_root import ProjectRoot

from python_facts_mcp.core.exception import (
    ProjectRootMissingError,
    ProjectRootRelativeError,
    ProjectRootUnsetError,
    TargetPathMissingError,
)

if TYPE_CHECKING:
    from collections.abc import Iterable
    from contextlib import AbstractContextManager
    from types import TracebackType

type ProjectRootProblem = ProjectRootUnsetError | ProjectRootRelativeError | ProjectRootMissingError


@dataclass(slots=True, kw_only=True, frozen=True)
class DeclaredProject:
    declared: str

    @property
    def path(self) -> Path:
        return Path(self.declared)

    def get_root_problem(self) -> ProjectRootProblem | None:
        if not self.declared:
            return ProjectRootUnsetError()

        if not self.path.is_absolute():
            return ProjectRootRelativeError(declared=self.declared)

        if not self.path.is_dir():
            return ProjectRootMissingError(declared=self.declared)

        return None

    def open_root(self) -> ProjectRoot:
        if problem := self.get_root_problem():
            raise problem

        return ProjectRoot(path=self.path)


def find_missing_target(root: ProjectRoot, paths: Iterable[str]) -> TargetPathMissingError | None:
    missing = next((path for path in paths if not root.resolve(path).exists()), None)
    if missing is None:
        return None

    return TargetPathMissingError(path=missing)


@dataclass(slots=True, kw_only=True, frozen=True)
class ToolErrorTranslator:
    def __enter__(self) -> None:
        return None

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if isinstance(exc, PythonAgentToolsError):
            raise ToolError(str(exc)) from exc


@dataclass(slots=True, kw_only=True, frozen=True)
class MCPCallStack:
    translator: AbstractContextManager[None]
    project: DeclaredProject

    def create_callstack(self) -> ExitStack:
        stack = ExitStack()
        stack.enter_context(self.translator)
        return stack


def resolve_declared_project() -> DeclaredProject:
    return DeclaredProject(declared=os.environ.get(PROJECT_ROOT_VARIABLE, ''))


def resolve_tool_call_stack() -> MCPCallStack:
    return MCPCallStack(translator=ToolErrorTranslator(), project=resolve_declared_project())


ToolCallStackDep = Annotated[MCPCallStack, Resolve(resolve_tool_call_stack)]
