import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.testing.sources import count_rule_matches

if TYPE_CHECKING:
    from test_harness.services.idioms.catalog import RuleCatalog


@dataclass(slots=True, kw_only=True, frozen=True)
class FirstArgumentCase:
    text: str
    is_set: bool


@dataclass(slots=True, kw_only=True, frozen=True)
class StrategyImport:
    statement: str
    module: str


class TestStrategyCallRules:
    strategy_imports = st.sampled_from((
        StrategyImport(statement='from hypothesis import strategies as st', module='st'),
        StrategyImport(statement='from hypothesis import strategies', module='strategies'),
        StrategyImport(statement='import hypothesis.strategies as hs', module='hs'),
        StrategyImport(statement='import hypothesis as h', module='h.strategies'),
    ))
    float_keywords = st.frozensets(
        st.sampled_from(('allow_nan', 'allow_infinity', 'min_value', 'width'))
    )
    regex_pieces = st.lists(
        st.sampled_from(('[A-Z]', r'\d', r'\w', r'\s', '[0-9]', '{3}', '-', 'x')),
        min_size=1,
    )
    first_arguments = st.sampled_from((
        FirstArgumentCase(text="{'a', 'b'}", is_set=True),
        FirstArgumentCase(text="set(('a', 'b'))", is_set=True),
        FirstArgumentCase(text="frozenset(('a',))", is_set=True),
        FirstArgumentCase(text='{n for n in range(3)}', is_set=True),
        FirstArgumentCase(text="('a', 'b')", is_set=False),
        FirstArgumentCase(text="['a', 'b']", is_set=False),
        FirstArgumentCase(text="sorted({'a', 'b'})", is_set=False),
    ))

    @given(keywords=float_keywords)
    @example(keywords=frozenset()).via('bare call')
    def test_floats_flagged_unless_nan_is_decided(
        self, rule_catalog: RuleCatalog, *, keywords: frozenset[str]
    ) -> None:
        arguments = ', '.join(f'{name}=1' for name in sorted(keywords))
        source = f'from hypothesis import strategies as st\nst.floats({arguments})\n'
        expected = int('allow_nan' not in keywords)
        assert count_rule_matches(rule_catalog, 'floats-allow-nan', source) == expected

    @given(pieces=regex_pieces, ascii_flag=st.booleans())
    @example(pieces=[r'\d'], ascii_flag=True).via('flagged ascii class')
    def test_regex_flagged_for_unicode_classes_without_ascii_flag(
        self, rule_catalog: RuleCatalog, *, pieces: list[str], ascii_flag: bool
    ) -> None:
        prefix = '(?a)' if ascii_flag else ''
        pattern = prefix + ''.join(pieces)
        source = f'import hypothesis.strategies as st\nst.from_regex(r{pattern!r})\n'
        unicode_class = re.search(r'\\[dws]', pattern) is not None
        expected = int(unicode_class and not ascii_flag)
        assert count_rule_matches(rule_catalog, 'regex-unicode-class', source) == expected

    @given(argument=first_arguments)
    def test_sampled_from_flagged_only_for_sets(
        self, rule_catalog: RuleCatalog, *, argument: FirstArgumentCase
    ) -> None:
        call = f'sampled_from({argument.text})'
        source = f'from hypothesis.strategies import sampled_from\n{call}\n'
        expected = int(argument.is_set)
        assert count_rule_matches(rule_catalog, 'sampled-from-set', source) == expected

    @pytest.mark.regression
    @given(imported=strategy_imports)
    @example(
        imported=StrategyImport(
            statement='import hypothesis.strategies', module='hypothesis.strategies'
        )
    ).via('regression: module path written in full')
    def test_filter_flagged_on_any_strategy_chain(
        self, rule_catalog: RuleCatalog, *, imported: StrategyImport
    ) -> None:
        module = imported.module
        chain = f'{module}.lists({module}.integers()).map(sorted).filter(bool)'
        source = f'{imported.statement}\n{chain}\n'
        assert count_rule_matches(rule_catalog, 'strategy-filter', source) == 1

    def test_builtin_filter_is_not_a_strategy_filter(self, rule_catalog: RuleCatalog) -> None:
        source = 'values = filter(None, [0, 1])\n'
        assert count_rule_matches(rule_catalog, 'strategy-filter', source) == 0


class TestFrameworkCallRules:
    budget_keywords = st.frozensets(st.sampled_from(('max_examples', 'deadline')))
    profile_names = st.sampled_from(('ci', 'dev', 'nightly'))
    assume_in_rule_and_helper = """
        from hypothesis import assume
        from hypothesis.stateful import rule

        @rule()
        def step(self, n):
            assume(n)

        def helper(n):
            assume(n)
    """

    @given(called=st.booleans())
    def test_yield_fixture_is_flagged_once_called_or_bare(
        self, rule_catalog: RuleCatalog, *, called: bool
    ) -> None:
        decorator = '@pytest.yield_fixture()' if called else '@pytest.yield_fixture'
        source = f'import pytest\n\n{decorator}\ndef old():\n    yield 1\n'
        assert count_rule_matches(rule_catalog, 'yield-fixture', source) == 1

    @given(name=profile_names, with_parent=st.booleans())
    @example(name='ci', with_parent=False).via('built-in ci settings dropped')
    def test_only_a_ci_profile_without_parent_is_flagged(
        self, rule_catalog: RuleCatalog, *, name: str, with_parent: bool
    ) -> None:
        parent = ", parent=settings.get_profile('ci')" if with_parent else ''
        source = (
            'from hypothesis import settings\n'
            f'settings.register_profile({name!r}{parent}, max_examples=10)\n'
        )
        expected = int(name == 'ci' and not with_parent)
        assert count_rule_matches(rule_catalog, 'ci-profile-parent', source) == expected

    @given(keywords=budget_keywords)
    def test_settings_allowed_only_for_health_checks(
        self, rule_catalog: RuleCatalog, *, keywords: frozenset[str]
    ) -> None:
        budget = [f'{name}=1' for name in sorted(keywords)]
        arguments = ', '.join(['suppress_health_check=[]', *budget])
        source = f'from hypothesis import settings\nsettings({arguments})\n'
        expected = int(bool(keywords))
        assert count_rule_matches(rule_catalog, 'settings-in-test', source) == expected

    def test_assume_flagged_only_inside_rules(self, rule_catalog: RuleCatalog) -> None:
        source = self.assume_in_rule_and_helper
        assert count_rule_matches(rule_catalog, 'assume-in-rule', source) == 1
