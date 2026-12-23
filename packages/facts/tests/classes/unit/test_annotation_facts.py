"""Annotation facts, and the aliases and expressions that must not produce them."""

import ast
import textwrap
from collections import Counter
from dataclasses import dataclass

from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.services.facts.annotations import create_annotation_detectors
from python_facts_mcp.services.facts.traversal import run_detectors


@dataclass(slots=True, kw_only=True, frozen=True)
class AnnotationCase:
    source: str
    expected: tuple[tuple[str, int], ...] = ()


def kinds_and_lines(source: str) -> Counter[tuple[str, int]]:
    tree = ast.parse(textwrap.dedent(source).strip())
    facts = run_detectors(tree, create_annotation_detectors())
    return Counter((fact.detail.kind, fact.line) for fact in facts)


class TestAnnotationDetectors:
    cases = st.sampled_from((
        AnnotationCase(
            source='def load(path: Annotated[str, Field()]) -> None:\n    pass\n',
            expected=(('inline_annotated', 1),),
        ),
        AnnotationCase(
            source='def port() -> Annotated[int, Range(1, 9)]:\n    return 8\n',
            expected=(('inline_annotated', 1),),
        ),
        AnnotationCase(
            source='class Config:\n    port: Annotated[int, Range(1, 9)]\n',
            expected=(('inline_annotated', 2),),
        ),
        AnnotationCase(
            source="""
                type Port = Annotated[int, Range(1, 9)]


                def connect(port: Port) -> None:
                    pass
            """,
        ),
        AnnotationCase(
            source="""
                def connect():
                    port: Annotated[int, Range(1, 9)] = 8
                    return port
            """,
        ),
        AnnotationCase(
            source='from __future__ import annotations\n',
            expected=(('future_annotations', 1),),
        ),
        AnnotationCase(source='from __future__ import generator_stop\n'),
        AnnotationCase(
            source='def load(data: Any) -> dict[str, Any]:\n    pass\n',
            expected=(('any_annotation', 1), ('any_annotation', 1)),
        ),
        AnnotationCase(
            source='class Config:\n    extra: typing.Any\n',
            expected=(('any_annotation', 2),),
        ),
        AnnotationCase(source='value = cast(Any, raw)\n'),
        AnnotationCase(
            source='Port: TypeAlias = int\n',
            expected=(('typealias_annotation', 1),),
        ),
        AnnotationCase(source='type Port = int\n'),
    ))

    @given(case=cases)
    def test_each_kind_fires_on_its_shape_only(self, *, case: AnnotationCase) -> None:
        assert kinds_and_lines(case.source) == Counter(case.expected)
