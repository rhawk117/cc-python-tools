import ast

from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.testing.sources import identifiers, last_expression, parse_sample


class TestImportMap:
    import_styles = st.sampled_from((
        'import hypothesis.strategies as {alias}',
        'from hypothesis import strategies as {alias}',
    ))

    @given(alias=identifiers, style=import_styles)
    @example(alias='st', style='from hypothesis import strategies as {alias}').via('common')
    def test_alias_resolves_to_module(self, *, alias: str, style: str) -> None:
        module = parse_sample(f'{style.format(alias=alias)}\n{alias}.floats()\n')
        call = last_expression(module)
        assert isinstance(call, ast.Call)
        assert module.imports.qualify(call.func) == 'hypothesis.strategies.floats'

    @given(alias=identifiers)
    def test_from_import_name_resolves(self, *, alias: str) -> None:
        module = parse_sample(f'from hypothesis import given as {alias}\n{alias}\n')
        assert module.imports.qualify(last_expression(module)) == 'hypothesis.given'

    @given(alias=identifiers)
    def test_unimported_name_keeps_its_own_name(self, *, alias: str) -> None:
        module = parse_sample(f'{alias}\n')
        assert module.imports.qualify(last_expression(module)) == alias
