"""How often one call of the facts server parses the files of the project."""

from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.parsing import sources

from tests.facts.support.server import CALLS_TOOL, SHOP, ProjectClient, build_project

if TYPE_CHECKING:
    from collections.abc import Callable


@dataclass(slots=True, kw_only=True, frozen=True)
class CountingParser:
    parse: Callable[[sources.SourceFile], sources.ParseOutcome]
    parsed: Counter[str] = field(default_factory=Counter)

    def parse_source(self, source: sources.SourceFile) -> sources.ParseOutcome:
        self.parsed[source.path] += 1
        return self.parse(source)


@pytest.fixture(scope='module')
def counted_client(tmp_path_factory: pytest.TempPathFactory) -> ProjectClient:
    root = build_project(tmp_path_factory.mktemp('counted'), SHOP)
    return ProjectClient(declared=str(root))


class TestMapCallsParsing:
    symbols = st.sampled_from((None, 'price'))
    details = st.sampled_from(('full', 'summary', 'counts'))

    def count_parses(self, client: ProjectClient, arguments: dict[str, Any]) -> Counter[str]:
        parser = CountingParser(parse=sources.parse_source)
        with pytest.MonkeyPatch.context() as patched:
            patched.setattr(sources, 'parse_source', parser.parse_source)
            client.read(CALLS_TOOL, arguments)

        return parser.parsed

    @given(symbol=symbols, detail=details)
    def test_one_call_parses_each_project_file_once(
        self, counted_client: ProjectClient, *, symbol: str | None, detail: str
    ) -> None:
        arguments = {'paths': ['src/shop/pricing.py'], 'symbol': symbol, 'detail': detail}

        parsed = self.count_parses(counted_client, arguments)

        assert parsed == Counter(path for path in SHOP if path.endswith('.py'))
