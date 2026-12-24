import ast
from collections import Counter
from dataclasses import dataclass

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.services.value.mutation import MutantGenerator


@st.composite
def comparison_functions(draw: st.DrawFn, name: str) -> str:
    operators = draw(st.lists(st.sampled_from(('<', '<=', '>', '>=', '==', '!=')), min_size=1))
    lines = [f'    flags.append(a {operator} b)' for operator in operators]
    return '\n'.join([f'def {name}(a, b, flags):', *lines, '    return flags'])


@st.composite
def one_line_functions(draw: st.DrawFn) -> str:
    operators = draw(st.lists(st.sampled_from(('+', '-', '*', '//')), min_size=1, max_size=6))
    terms = ''.join(f' {operator} 1' for operator in operators)
    return f'def compute(a):\n    return a{terms}'


@dataclass(slots=True, kw_only=True, frozen=True)
class ReturnCase:
    statement: str
    mutated: bool


class TestMutantGenerator:
    compare_functions = comparison_functions('compare')
    other_functions = comparison_functions('other')
    return_cases = st.sampled_from((
        ReturnCase(statement='return None', mutated=False),
        ReturnCase(statement='return', mutated=False),
        ReturnCase(statement='return value', mutated=True),
        ReturnCase(statement='return value + 1', mutated=True),
    ))
    annotated_source = """
@dataclass(frozen=True)
class Box(Base, frozen=True):
    '''Holds 3 values.'''

    size: Annotated[int, Ge(1)] = 2

    def grow(self, step: Literal[1] = 1) -> int:
        '''Return the size after 1 step.'''
        return self.size + step
"""

    @given(source=compare_functions)
    def test_every_mutant_parses_and_differs(self, *, source: str) -> None:
        original = ast.unparse(ast.parse(source))
        unchanged = {
            mutant.label
            for mutant in MutantGenerator(source=source).iter_mutants()
            if ast.unparse(ast.parse(mutant.source)) == original
        }
        assert not unchanged

    @given(source=compare_functions)
    def test_each_comparison_yields_one_mutant(self, *, source: str) -> None:
        comparisons = sum(isinstance(node, ast.Compare) for node in ast.walk(ast.parse(source)))
        kinds = Counter(mutant.kind for mutant in MutantGenerator(source=source).iter_mutants())
        assert kinds['comparison'] == comparisons

    @pytest.mark.regression
    @given(source=one_line_functions())
    @example(source='def compute(a):\n    return a * 2 * 2').via(
        'regression: equal faults on a line'
    )
    def test_no_two_mutants_share_a_label(self, *, source: str) -> None:
        labels = Counter(mutant.label for mutant in MutantGenerator(source=source).iter_mutants())
        shared = {label for label, count in labels.items() if count > 1}
        assert not shared

    @given(case=return_cases)
    def test_returning_none_already_is_not_mutated_to_none(self, *, case: ReturnCase) -> None:
        source = f'def give(value):\n    {case.statement}\n'
        kinds = Counter(mutant.kind for mutant in MutantGenerator(source=source).iter_mutants())
        assert kinds['return'] == int(case.mutated)

    def test_decorators_class_keywords_annotations_and_docstrings_are_left_alone(
        self,
    ) -> None:
        mutants = MutantGenerator(source=self.annotated_source).iter_mutants()
        changes = {(mutant.line, mutant.replacement.description) for mutant in mutants}
        assert changes == {
            (6, '2 -> 3'),
            (8, '1 -> 2'),
            (10, 'Add -> Sub'),
            (10, 'return value -> return None'),
        }

    @given(source=compare_functions, other=other_functions)
    def test_function_filter_keeps_mutants_inside_the_function(
        self, *, source: str, other: str
    ) -> None:
        combined = f'{source}\n\n\n{other}\n'
        last_line = source.count('\n') + 1
        mutants = MutantGenerator(source=combined, function_name='compare').iter_mutants()
        outside = {mutant.label for mutant in mutants if mutant.line > last_line}
        assert not outside
