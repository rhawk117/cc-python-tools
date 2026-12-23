"""One exception class per way an idiom catalog or check can fail."""

from typing import TYPE_CHECKING

from python_agent_tools_core.core.exception import PythonAgentToolsError

if TYPE_CHECKING:
    from importlib.resources.abc import Traversable
    from pathlib import Path


class IdiomCheckError(PythonAgentToolsError):
    pass


class InvalidCatalogError(IdiomCheckError):
    def __init__(self, *, rules_file: Traversable, reason: str) -> None:
        self.rules_file = rules_file
        super().__init__(f'{rules_file} is not a valid idiom catalog: {reason}')


class UnreadableCatalogError(IdiomCheckError):
    def __init__(self, *, rules_file: Traversable, reason: str) -> None:
        self.rules_file = rules_file
        super().__init__(f'cannot read the idiom catalog {rules_file}: {reason}')


class InvalidSnippetError(IdiomCheckError):
    def __init__(self, *, rule_name: str, snippet: str) -> None:
        self.rule_name = rule_name
        self.snippet = snippet
        super().__init__(f'{rule_name}: cannot parse {snippet!r}')


class MissedExampleError(IdiomCheckError):
    def __init__(self, *, rule_name: str, example: str) -> None:
        self.rule_name = rule_name
        self.example = example
        super().__init__(f'{rule_name}: the rule misses its example {example!r}')


class UnexpectedMatchError(IdiomCheckError):
    def __init__(self, *, rule_name: str, example: str) -> None:
        self.rule_name = rule_name
        self.example = example
        super().__init__(f'{rule_name}: the rule matches its ignore example {example!r}')


class UnboundWriteVariableError(IdiomCheckError):
    def __init__(self, *, rule_name: str, variable: str) -> None:
        self.rule_name = rule_name
        self.variable = variable
        super().__init__(
            f'{rule_name}: intent or write uses ${variable}, which a pattern never binds'
        )


class StaleReferenceError(IdiomCheckError):
    def __init__(self, *, path: Path, difference: str) -> None:
        self.path = path
        self.difference = difference
        super().__init__(f'{path} is stale; regenerate it with the table command\n{difference}')


class SelfCheckFindingError(IdiomCheckError):
    def __init__(self, *, location: str, rule_name: str) -> None:
        self.location = location
        self.rule_name = rule_name
        super().__init__(f'{location}: the skill breaks its own rule {rule_name}')
