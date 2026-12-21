from typing import TYPE_CHECKING

from hypothesis import example, given
from hypothesis import strategies as st

from tests.harness.support.sources import count_rule_matches, identifiers

if TYPE_CHECKING:
    from test_harness.idioms.catalog import RuleCatalog


class TestGivenFixtureMatch:
    fixture_in_other_class = """
        import pytest
        from hypothesis import given, strategies as st

        class TestOwner:
            @pytest.fixture
            def {fixture}(self):
                return 1

        class TestOther:
            @given(n=st.integers())
            def test_value(self, {fixture}, n):
                pass
    """
    fixture_in_same_class = """
        import pytest
        from hypothesis import given, strategies as st

        class TestOwner:
            @pytest.fixture
            def {fixture}(self):
                return 1

            @given(n=st.integers())
            def test_value(self, {fixture}, n):
                pass
    """

    @given(fixture=identifiers)
    def test_fixture_of_another_class_is_not_visible(
        self, rule_catalog: RuleCatalog, *, fixture: str
    ) -> None:
        source = self.fixture_in_other_class.format(fixture=fixture)
        assert count_rule_matches(rule_catalog, 'given-function-fixture', source) == 0

    @given(fixture=identifiers)
    @example(fixture='xharness').via('typical name')
    def test_fixture_of_own_class_is_visible(
        self, rule_catalog: RuleCatalog, *, fixture: str
    ) -> None:
        source = self.fixture_in_same_class.format(fixture=fixture)
        assert count_rule_matches(rule_catalog, 'given-function-fixture', source) == 1

    @given(builtin=st.sampled_from(('tmp_path', 'capsys', 'caplog', 'monkeypatch')))
    def test_builtin_function_fixture_is_flagged(
        self, rule_catalog: RuleCatalog, *, builtin: str
    ) -> None:
        source = (
            'from hypothesis import given, strategies as st\n'
            f'@given(n=st.integers())\ndef test_value({builtin}, n):\n    pass\n'
        )
        assert count_rule_matches(rule_catalog, 'given-function-fixture', source) == 1

    @given(builtin=st.sampled_from(('tmp_path', 'capsys')))
    def test_positional_given_binds_the_rightmost_parameters(
        self, rule_catalog: RuleCatalog, *, builtin: str
    ) -> None:
        source = (
            'from hypothesis import given, strategies as st\n'
            f'@given(st.integers())\ndef test_value({builtin}, n):\n    pass\n'
        )
        assert count_rule_matches(rule_catalog, 'given-function-fixture', source) == 1

    def test_session_fixture_is_allowed(self, rule_catalog: RuleCatalog) -> None:
        source = (
            'import pytest\nfrom hypothesis import given, strategies as st\n'
            "@pytest.fixture(scope='session')\ndef root():\n    return 1\n"
            '@given(n=st.integers())\ndef test_value(root, n):\n    pass\n'
        )
        assert count_rule_matches(rule_catalog, 'given-function-fixture', source) == 0


class TestScopedFixtureMethodMatch:
    scopes = st.sampled_from(('function', 'class', 'module', 'package', 'session'))

    @given(scope=scopes, as_classmethod=st.booleans())
    def test_wider_scoped_method_needs_classmethod(
        self, rule_catalog: RuleCatalog, *, scope: str, as_classmethod: bool
    ) -> None:
        decorator = '    @classmethod\n' if as_classmethod else ''
        source = (
            f'import pytest\nclass TestHolder:\n    @pytest.fixture(scope={scope!r})\n'
            f'{decorator}    def shared(self):\n        return 1\n'
        )
        expected = int(scope != 'function' and not as_classmethod)
        assert count_rule_matches(rule_catalog, 'scoped-fixture-method', source) == expected


class TestAssertHelperMatch:
    @given(name=identifiers, hides=st.booleans())
    def test_helper_must_hide_its_frame(
        self, rule_catalog: RuleCatalog, *, name: str, hides: bool
    ) -> None:
        first_line = '__tracebackhide__ = True' if hides else 'value = 1'
        source = f'def assert_{name}(value):\n    {first_line}\n    assert value\n'
        expected = int(not hides)
        assert count_rule_matches(rule_catalog, 'assert-helper-traceback', source) == expected
