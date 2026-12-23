"""Class decorator, base, special method and ClassVar facts, and their look-alikes."""

import ast
import textwrap
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.schemas.shape_records import (
    ClassMethod,
    ClassVarAnnotation,
    ConstantFlag,
    DataclassDecorator,
    ExpressionFlag,
    HandwrittenInit,
    OperatorOverload,
    PostInit,
)
from python_facts_mcp.services.facts.classes import create_class_detectors
from python_facts_mcp.services.facts.traversal import run_detectors

if TYPE_CHECKING:
    from python_facts_mcp.schemas.facts import Fact, FactDetail

CLASSMETHOD_FACTORY = """
    class Parser:
        @classmethod
        def build(cls):
            return cls()
"""
DATACLASS_WITH_CLASSVAR = """
    @dataclass
    class Point:
        origin: ClassVar[int] = 0
"""
PLAIN_INIT = """
    class Account:
        def __init__(self, owner):
            self.owner = owner
"""
POST_INIT = """
    @dataclass
    class Account:
        owner: str

        def __post_init__(self):
            check(self.owner)
"""


@dataclass(slots=True, kw_only=True, frozen=True)
class KindCase:
    source: str
    expected: tuple[tuple[str, int], ...] = ()


@dataclass(slots=True, kw_only=True, frozen=True)
class DetailCase:
    source: str
    expected: FactDetail


def decorated_point(decorator: str) -> str:
    return f'@{decorator}\nclass Point:\n    x: int\n'


def detect_facts(source: str) -> list[Fact]:
    tree = ast.parse(textwrap.dedent(source).strip())
    return list(run_detectors(tree, create_class_detectors()))


class TestClassShapeDetectors:
    unset = ConstantFlag(value=False)
    enabled = ConstantFlag(value=True)
    kind_cases = st.sampled_from((
        KindCase(
            source="""
                class Parser:
                    @staticmethod
                    def parse(text):
                        return text
            """,
            expected=(('staticmethod', 2),),
        ),
        KindCase(source=CLASSMETHOD_FACTORY, expected=(('classmethod', 2),)),
        KindCase(source='class _Cache:\n    pass\n', expected=(('private_class', 1),)),
        KindCase(source=decorated_point('dataclass(frozen=True)'), expected=(('dataclass', 1),)),
        KindCase(source=DATACLASS_WITH_CLASSVAR, expected=(('dataclass', 1), ('classvar', 3))),
        KindCase(source='limit: ClassVar[int] = 3\n'),
        KindCase(
            source="""
                @runtime_checkable
                class Reader(Protocol):
                    def read(self) -> str: ...
            """,
            expected=(('runtime_checkable', 1), ('protocol', 2)),
        ),
        KindCase(source='class Reader(Protocol[T]):\n    pass\n', expected=(('protocol', 1),)),
        KindCase(source='class Base(ABC):\n    pass\n', expected=(('abc_base', 1),)),
        KindCase(
            source='class Base(metaclass=abc.ABCMeta):\n    pass\n',
            expected=(('abc_base', 1),),
        ),
        KindCase(source=PLAIN_INIT, expected=(('handwritten_init', 2),)),
        KindCase(source='def __init__(self):\n    pass\n'),
        KindCase(source=POST_INIT, expected=(('dataclass', 1), ('post_init', 5))),
        KindCase(
            source="""
                class Money:
                    def __add__(self, other):
                        return other

                    def __eq__(self, other):
                        return True

                    def __repr__(self):
                        return 'Money'
            """,
            expected=(('operator_overload', 2), ('operator_overload', 5)),
        ),
    ))
    detail_cases = st.sampled_from((
        DetailCase(
            source=decorated_point('dataclass(frozen=True, slots=True)'),
            expected=DataclassDecorator(frozen=enabled, slots=enabled, kw_only=unset),
        ),
        DetailCase(
            source=decorated_point('dataclass'),
            expected=DataclassDecorator(frozen=unset, slots=unset, kw_only=unset),
        ),
        DetailCase(
            source=decorated_point('dataclasses.dataclass(kw_only=KEYED)'),
            expected=DataclassDecorator(
                frozen=unset, slots=unset, kw_only=ExpressionFlag(source='KEYED')
            ),
        ),
        DetailCase(source=CLASSMETHOD_FACTORY, expected=ClassMethod(returns_cls_call=True)),
        DetailCase(
            source=CLASSMETHOD_FACTORY.replace('return cls()', 'return describe(cls)'),
            expected=ClassMethod(returns_cls_call=False),
        ),
        DetailCase(
            source="""
                class LimitError(ValueError):
                    def __init__(self, limit):
                        super().__init__(limit)
                        self.limit = limit
            """,
            expected=HandwrittenInit(statements=2, exception_class=True),
        ),
        DetailCase(
            source=PLAIN_INIT,
            expected=HandwrittenInit(statements=1, exception_class=False),
        ),
        DetailCase(source=POST_INIT, expected=PostInit(statements=1)),
        DetailCase(
            source=DATACLASS_WITH_CLASSVAR,
            expected=ClassVarAnnotation(in_dataclass=True),
        ),
        DetailCase(
            source='class Registry:\n    entries: ClassVar[dict[str, int]] = {}\n',
            expected=ClassVarAnnotation(in_dataclass=False),
        ),
        DetailCase(
            source='class Grid:\n    def __getitem__(self, key):\n        return key\n',
            expected=OperatorOverload(operator='__getitem__'),
        ),
    ))

    @given(case=kind_cases)
    def test_each_kind_fires_on_its_shape_only(self, *, case: KindCase) -> None:
        found = Counter((fact.detail.kind, fact.line) for fact in detect_facts(case.source))

        assert found == Counter(case.expected)

    @given(case=detail_cases)
    def test_details_describe_the_class_shape(self, *, case: DetailCase) -> None:
        facts = detect_facts(case.source)

        [detail] = (fact.detail for fact in facts if fact.detail.kind == case.expected.kind)

        assert detail == case.expected

    def test_flags_reach_the_document_typed(self) -> None:
        facts = detect_facts(decorated_point('dataclass(frozen=FLAG, slots=True)'))

        assert facts[0].detail.model_dump(mode='json') == {
            'frozen': {'source': 'FLAG', 'kind': 'expression'},
            'slots': {'value': True, 'kind': 'constant'},
            'kw_only': {'value': False, 'kind': 'constant'},
            'kind': 'dataclass',
        }
