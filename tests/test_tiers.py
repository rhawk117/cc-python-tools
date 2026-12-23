import os
import sys
from dataclasses import dataclass
from functools import partial
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import TYPE_CHECKING

import anyio
import pytest
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from subprocess import CompletedProcess
    from types import ModuleType

TEST_BODY = 'def test_it() -> None:\n    assert True\n'
ROOT = Path('/repo')
ROOT_CONFTEST = Path(__file__).parent.parent.joinpath('conftest.py')


def load_root_conftest() -> ModuleType:
    spec = spec_from_file_location('root_conftest_under_test', ROOT_CONFTEST)
    assert spec
    assert spec.loader
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ROOT_CONFTEST_MODULE = load_root_conftest()
TIER_NAMES_BY_TREE = ROOT_CONFTEST_MODULE.TIER_NAMES_BY_TREE
CORE_TIER_NAMES = ROOT_CONFTEST_MODULE.CORE_TIER_NAMES
get_tier_tree = ROOT_CONFTEST_MODULE.get_tier_tree
has_tier_directory = ROOT_CONFTEST_MODULE.has_tier_directory


@dataclass(slots=True, kw_only=True, frozen=True)
class StrayCase:
    tree: str
    tiers: str


@dataclass(slots=True, kw_only=True, frozen=True)
class TieredCase:
    tree: str
    tier: str


@pytest.mark.unit
class TestGetTierTree:
    trees = st.sampled_from(sorted(TIER_NAMES_BY_TREE))

    @given(tree=trees)
    def test_path_under_a_tree_is_located_with_its_relative_parts(self, *, tree: str) -> None:
        path = ROOT.joinpath('packages', tree, 'tests', 'concept', 'unit', 'test_a.py')

        assert get_tier_tree(ROOT, path) == (tree, ('concept', 'unit', 'test_a.py'))

    def test_path_outside_every_tree_is_not_located(self) -> None:
        assert get_tier_tree(ROOT, ROOT.joinpath('tests', 'test_tiers.py')) is None


@pytest.mark.unit
class TestHasTierDirectory:
    core_tiers = st.sampled_from(('unit', 'integration', 'smoke'))

    @given(tier=core_tiers)
    def test_core_tier_directory_is_recognised(self, *, tier: str) -> None:
        assert has_tier_directory('core', ('concept', tier, 'test_a.py'))

    def test_e2e_belongs_to_docs_only(self) -> None:
        parts = ('concept', 'e2e', 'test_a.py')

        assert has_tier_directory('docs', parts)
        assert not has_tier_directory('core', parts)

    def test_module_directly_under_the_concept_has_no_tier(self) -> None:
        assert not has_tier_directory('docs', ('concept', 'test_a.py'))

    def test_unknown_directory_is_not_a_tier(self) -> None:
        assert not has_tier_directory('docs', ('concept', 'helpers', 'test_a.py'))

    @given(tier=st.sampled_from(sorted(CORE_TIER_NAMES)))
    def test_hooks_and_facts_take_the_core_tiers(self, *, tier: str) -> None:
        assert has_tier_directory('hooks', ('concept', tier, 'test_a.py'))
        assert has_tier_directory('facts', ('concept', tier, 'test_a.py'))

    def test_e2e_belongs_to_facts(self) -> None:
        assert has_tier_directory('facts', ('concept', 'e2e', 'test_a.py'))

    def test_e2e_is_not_a_hooks_tier(self) -> None:
        assert not has_tier_directory('hooks', ('concept', 'e2e', 'test_a.py'))

    def test_hooks_path_is_located_under_its_tree(self) -> None:
        path = ROOT.joinpath('packages', 'hooks', 'tests', 'concept', 'unit', 'test_a.py')

        assert get_tier_tree(ROOT, path) == ('hooks', ('concept', 'unit', 'test_a.py'))

    def test_facts_path_is_located_under_its_tree(self) -> None:
        path = ROOT.joinpath('packages', 'facts', 'tests', 'concept', 'e2e', 'test_a.py')

        assert get_tier_tree(ROOT, path) == ('facts', ('concept', 'e2e', 'test_a.py'))


@pytest.mark.integration
class TestDocsTierCollection:
    stray_cases = st.sampled_from((
        StrayCase(tree='docs', tiers='e2e, integration, smoke, unit'),
        StrayCase(tree='hooks', tiers='integration, smoke, unit'),
    ))
    tiered_cases = st.sampled_from((
        TieredCase(tree='docs', tier='unit'),
        TieredCase(tree='docs', tier='integration'),
        TieredCase(tree='docs', tier='smoke'),
        TieredCase(tree='docs', tier='e2e'),
        TieredCase(tree='facts', tier='e2e'),
    ))

    def run_project(self, root: Path, module: str, *arguments: str) -> CompletedProcess[bytes]:
        root.joinpath('conftest.py').write_text(ROOT_CONFTEST.read_text('utf-8'), 'utf-8')
        root.joinpath('pytest.ini').write_text(
            '[pytest]\nmarkers =\n    unit: unit tier\n    integration: integration tier\n'
            '    smoke: smoke tier\n    e2e: e2e tier\n',
            'utf-8',
        )
        module_path = root.joinpath(module)
        module_path.parent.mkdir(parents=True)
        module_path.write_text(TEST_BODY, 'utf-8')
        environment = {
            name: value for name, value in os.environ.items() if name != 'PYTEST_ADDOPTS'
        }
        command = (sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *arguments)
        return anyio.run(
            partial(anyio.run_process, command, cwd=root, env=environment, check=False)
        )

    @given(case=stray_cases)
    def test_module_outside_a_tier_directory_fails_collection(
        self, tmp_path_factory: pytest.TempPathFactory, *, case: StrayCase
    ) -> None:
        root = tmp_path_factory.mktemp('stray')

        result = self.run_project(root, f'packages/{case.tree}/tests/concept/test_stray.py')

        assert result.returncode == pytest.ExitCode.INTERRUPTED
        output = pytest.LineMatcher(result.stdout.decode().splitlines())
        output.fnmatch_lines([f'*pytest.UsageError*{case.tiers}*'])

    @given(case=tiered_cases)
    def test_module_in_a_tier_directory_gets_the_tier_marker(
        self, tmp_path_factory: pytest.TempPathFactory, *, case: TieredCase
    ) -> None:
        root = tmp_path_factory.mktemp('tiered')
        module = f'packages/{case.tree}/tests/concept/{case.tier}/test_tiered.py'

        result = self.run_project(root, module, '-m', case.tier)

        assert result.returncode == pytest.ExitCode.OK
        output = pytest.LineMatcher(result.stdout.decode().splitlines())
        output.fnmatch_lines(['1 passed in *'])
