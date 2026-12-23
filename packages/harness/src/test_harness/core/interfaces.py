"""The Protocols of the test-harness commands and mutation operators."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    import ast
    from collections.abc import Iterator

    from test_harness.schemas.domain_types import ExitCode
    from test_harness.services.value.mutation import MutantKind, Replacement


@runtime_checkable
class RenderedReport(Protocol):
    def render_json(self) -> str: ...

    def render_text(self) -> str: ...


@runtime_checkable
class Command[Context](Protocol):
    def run(self, context: Context) -> ExitCode: ...


@runtime_checkable
class MutationOperator(Protocol):
    @property
    def kind(self) -> MutantKind: ...

    def propose(self, node: ast.AST) -> Iterator[Replacement]: ...
