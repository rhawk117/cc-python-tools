"""The names a candidate may point at in one file, and the line each is defined on."""

import ast
from typing import TYPE_CHECKING

from worker_orchestration.services.suites.shapes import is_function

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from worker_orchestration.services.suites.examples import SuiteModuleSurvey


def iter_definitions(
    body: Sequence[ast.stmt], owners: tuple[str, ...]
) -> Iterator[tuple[str, int]]:
    for node in body:
        if is_function(node):
            yield node.name, node.lineno
            yield '.'.join((*owners, node.name)), node.lineno
            yield '::'.join((*owners, node.name)), node.lineno

        if isinstance(node, ast.ClassDef):
            yield '.'.join((*owners, node.name)), node.lineno
            yield from iter_definitions(node.body, (*owners, node.name))


def map_subject_lines(survey: SuiteModuleSurvey) -> dict[str, int]:
    return dict(iter_definitions(survey.tree.body, ()))


def map_test_lines(survey: SuiteModuleSurvey) -> dict[str, int]:
    return {function.name: function.node.lineno for function in survey.iter_test_functions()}
