import ast
import textwrap

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.services.suites.shapes import (
    INVERSE_WORDS,
    CoveredNames,
    SourceShapes,
)

nouns = st.from_regex(r'[a-z]{2,8}', fullmatch=True)
NOTHING_COVERED = CoveredNames(property_names=frozenset(), machine_names=frozenset())


def read_shapes(source: str, covered: CoveredNames = NOTHING_COVERED) -> SourceShapes:
    return SourceShapes(
        relative_path='src/pkg/sample.py',
        tree=ast.parse(textwrap.dedent(source)),
        covered=covered,
    )


class TestRoundTrips:
    @pytest.mark.regression
    @given(words=st.sampled_from(INVERSE_WORDS), noun=nouns)
    @example(words=('to', 'from'), noun='to').via('regression: the noun repeats the word')
    def test_inverse_names_form_a_pair(self, *, words: tuple[str, str], noun: str) -> None:
        word, inverse = words
        shapes = read_shapes(
            f'def {word}_{noun}(value):\n    return value\n\n'
            f'def {inverse}_{noun}(value):\n    return value\n'
        )
        pairs = {frozenset(draft.subjects) for draft in shapes.find_round_trips()}
        assert frozenset({f'{word}_{noun}', f'{inverse}_{noun}'}) in pairs

    @given(noun=nouns)
    def test_a_lone_function_forms_no_pair(self, *, noun: str) -> None:
        shapes = read_shapes(f'def encode_{noun}(value):\n    return value\n')
        assert not shapes.find_round_trips()

    def test_a_pair_a_property_already_names_is_skipped(self) -> None:
        covered = CoveredNames(
            property_names=frozenset({'encode_order', 'decode_order'}),
            machine_names=frozenset(),
        )
        shapes = read_shapes(
            'def encode_order(o):\n    return o\n\ndef decode_order(o):\n    return o\n',
            covered,
        )
        assert not shapes.find_round_trips()


class TestStateMachines:
    CART = """
        class Cart:
            def add_item(self, sku):
                self.items.append(sku)

            def remove_item(self, sku):
                self.items.remove(sku)

            def count_items(self):
                return len(self.items)
    """

    def test_a_class_with_two_mutators_is_a_candidate(self) -> None:
        [candidate] = read_shapes(self.CART).find_state_machines()
        class_name, *mutators = candidate.subjects
        assert class_name == 'Cart'
        assert set(mutators) == {'add_item', 'remove_item'}

    def test_a_class_with_one_mutator_is_not(self) -> None:
        shapes = read_shapes("""
            class Counter:
                def bump(self):
                    self.count += 1

                def read(self):
                    return self.count
        """)
        assert not shapes.find_state_machines()

    def test_a_class_a_machine_already_names_is_skipped(self) -> None:
        covered = CoveredNames(property_names=frozenset(), machine_names=frozenset({'Cart'}))
        assert not read_shapes(self.CART, covered).find_state_machines()
