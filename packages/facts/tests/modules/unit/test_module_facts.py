"""Module-level state and process state facts, and the look-alikes that must not produce them."""

import ast
import textwrap
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.schemas.module_records import ModuleLevelCall, MutableModuleGlobal
from python_facts_mcp.services.facts.module_state import create_module_state_detectors
from python_facts_mcp.services.facts.traversal import run_detectors

if TYPE_CHECKING:
    from python_facts_mcp.schemas.facts import Fact, FactDetail

MAIN_GUARDED = """
if {guard}:
    main()
"""
MAIN_GUARD_WITH_ELSE = """
if __name__ == '__main__':
    main()
else:
    register()
"""
ORDER_BY_RANK = """
def order(items):
    return sorted(items, key=lambda item: item.rank)
"""


@dataclass(slots=True, kw_only=True, frozen=True)
class KindCase:
    source: str
    expected: tuple[tuple[str, int], ...] = ()


@dataclass(slots=True, kw_only=True, frozen=True)
class DetailCase:
    source: str
    expected: tuple[FactDetail, ...]


def collect_module_state_facts(source: str) -> tuple[Fact, ...]:
    tree = ast.parse(textwrap.dedent(source).lstrip())
    return tuple(run_detectors(tree, create_module_state_detectors()))


class TestModuleStateDetectors:
    kind_cases = st.sampled_from((
        KindCase(source='REGISTRY = []\n', expected=(('mutable_module_global', 1),)),
        KindCase(source='CACHE = defaultdict(list)\n', expected=(('mutable_module_global', 1),)),
        KindCase(
            source='ORDER = collections.OrderedDict()\n',
            expected=(('mutable_module_global', 1),),
        ),
        KindCase(source="NAMES = ('alpha', 'beta')\n"),
        KindCase(source='def build():\n    items = []\n    return items\n'),
        KindCase(
            source='def bump():\n    global counter\n    counter += 1\n',
            expected=(('global_statement', 2),),
        ),
        KindCase(source='logging.basicConfig()\n', expected=(('module_level_call', 1),)),
        KindCase(source=MAIN_GUARDED.format(guard="__name__ == '__main__'")),
        KindCase(source=MAIN_GUARDED.format(guard="'__main__' == __name__")),
        KindCase(source=MAIN_GUARD_WITH_ELSE, expected=(('module_level_call', 4),)),
        KindCase(source='def run():\n    main()\n'),
        KindCase(
            source="import sys\nsys.path.insert(0, 'src')\n",
            expected=(('module_level_call', 2), ('sys_path_mutation', 2)),
        ),
        KindCase(
            source='def reset():\n    sys.path[:] = []\n',
            expected=(('sys_path_mutation', 2),),
        ),
        KindCase(source='def roots():\n    return list(sys.path)\n'),
        KindCase(
            source="def token():\n    return os.environ['TOKEN']\n",
            expected=(('os_environ', 2),),
        ),
        KindCase(
            source="HANDLERS = {'stop': lambda: None}\n",
            expected=(('mutable_module_global', 1), ('lambda_in_collection', 1)),
        ),
        KindCase(source=ORDER_BY_RANK),
    ))
    detail_cases = st.sampled_from((
        DetailCase(
            source='ITEMS: list[str] = []\n',
            expected=(MutableModuleGlobal(name='ITEMS'),),
        ),
        DetailCase(
            source='FIRST = SECOND = {}\n',
            expected=(MutableModuleGlobal(name='FIRST'), MutableModuleGlobal(name='SECOND')),
        ),
        DetailCase(source='app.run(debug=True)\n', expected=(ModuleLevelCall(call='app.run'),)),
    ))

    @given(case=kind_cases)
    def test_each_kind_fires_on_its_shape_only(self, *, case: KindCase) -> None:
        facts = collect_module_state_facts(case.source)

        assert Counter((fact.detail.kind, fact.line) for fact in facts) == Counter(case.expected)

    @given(case=detail_cases)
    def test_details_name_the_state(self, *, case: DetailCase) -> None:
        facts = collect_module_state_facts(case.source)

        assert Counter(fact.detail for fact in facts) == Counter(case.expected)
