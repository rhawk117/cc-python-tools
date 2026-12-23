"""Which catalog entries a jump meets, and what the bundled catalog holds."""

from itertools import pairwise

from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.schemas.version import PythonVersion
from python_upgrade.schemas.changes import ChangeCatalog, load_change_catalog
from python_upgrade.services.changes import JumpChanges, VersionJump


def load_bundled_catalog() -> ChangeCatalog:
    catalog = load_change_catalog()
    assert isinstance(catalog, ChangeCatalog)
    return catalog


def create_changes(since: int, target: int) -> JumpChanges:
    jump = VersionJump(
        since=PythonVersion(text=f'3.{since}'), target=PythonVersion(text=f'3.{target}')
    )
    return JumpChanges(jump=jump, catalog=load_bundled_catalog())


class TestJump:
    minors = st.integers(min_value=10, max_value=40)

    @given(since=minors, target=minors)
    @example(since=14, target=15).via('one version')
    @example(since=39, target=40).via('newer than the catalog')
    def test_every_version_after_the_old_minimum_is_covered_or_named(
        self, *, since: int, target: int
    ) -> None:
        changes = create_changes(since, target)
        expected = {f'3.{minor}' for minor in range(since + 1, target + 1)}
        assert changes.covered.keys() ^ set(changes.uncovered) == expected

    @given(target=st.integers(min_value=16, max_value=40))
    def test_an_uncovered_version_points_at_its_whats_new_page(self, *, target: int) -> None:
        *_, last = create_changes(15, target).render()
        assert last.endswith(f'https://docs.python.org/3.{target}/whatsnew/3.{target}.html') is (
            f'3.{target}' not in load_bundled_catalog().versions
        )


class TestBundledCatalog:
    def test_versions_follow_each_other_without_a_gap(self) -> None:
        minors = [PythonVersion(text=text).minor for text in load_bundled_catalog().versions]
        assert {after - before for before, after in pairwise(minors)} == {1}

    def test_every_idiom_has_a_safety_question_or_a_ruff_rule_or_is_a_backport(self) -> None:
        unguarded = {
            idiom.name
            for changes in load_bundled_catalog().versions.values()
            for idiom in changes.idioms
            if not idiom.ask and not idiom.ruff and 'package' not in idiom.old
        }
        assert unguarded == set()
