"""Failures of the Claude Code hooks."""

from python_agent_tools_core.core.exception import PythonAgentToolsError


class UnreadableCommandError(PythonAgentToolsError):
    def __init__(self, *, reason: str) -> None:
        self.reason = reason
        super().__init__(f'cannot read the shell command: {reason}')
