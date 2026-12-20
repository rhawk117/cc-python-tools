"""Template: an object assembled from parts that other modules own.

Copy the shape: the class owns a mutable container that only its intent method
changes, and that method returns Self, so the edge factory chains parts in one
expression and the class never imports them. A conditional part is a plain statement.
"""

from dataclasses import dataclass, field
from typing import Literal, Protocol, Self, runtime_checkable

type CommandName = Literal['join', 'leave', 'kick']


@runtime_checkable
class CommandHandler(Protocol):
    def handle(self, user: str) -> str: ...


type CommandHandlers = dict[CommandName, CommandHandler]


@dataclass(slots=True, kw_only=True, frozen=True)
class JoinHandler:
    room_name: str

    def handle(self, user: str) -> str:
        return f'{user} joined {self.room_name}'


@dataclass(slots=True, kw_only=True, frozen=True)
class LeaveHandler:
    room_name: str

    def handle(self, user: str) -> str:
        return f'{user} left {self.room_name}'


@dataclass(slots=True, kw_only=True, frozen=True)
class KickHandler:
    room_name: str

    def handle(self, user: str) -> str:
        return f'{user} was removed from {self.room_name}'


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandRouter:
    command_handlers: CommandHandlers = field(default_factory=dict)

    def mount(self, command_handlers: CommandHandlers) -> Self:
        self.command_handlers.update(command_handlers)
        return self

    def dispatch(self, command_name: CommandName, user: str) -> str:
        return self.command_handlers[command_name].handle(user)


def create_room_commands(room_name: str) -> CommandHandlers:
    return {
        'join': JoinHandler(room_name=room_name),
        'leave': LeaveHandler(room_name=room_name),
    }


def create_moderation_commands(room_name: str) -> CommandHandlers:
    return {'kick': KickHandler(room_name=room_name)}


def create_command_router(room_name: str, *, allow_moderation: bool) -> CommandRouter:
    command_router = CommandRouter().mount(create_room_commands(room_name))
    if allow_moderation:
        command_router.mount(create_moderation_commands(room_name))

    return command_router
