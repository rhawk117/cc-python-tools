"""Protocols of the Claude Code hooks."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from python_agent_hooks.schemas.payload import HookAnswer, HookInput


@runtime_checkable
class HookHandler(Protocol):
    async def handle(self, hook_input: HookInput) -> HookAnswer | None: ...
