"""Which releases support a Python version, and which support its free-threaded build."""

from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.schemas.version import PythonVersion
from python_upgrade.schemas.releases import Release, create_target
from python_upgrade.services.support import ReleasePolicy

LINUX = 'manylinux_2_28_x86_64'
minors = st.integers(min_value=9, max_value=30)


def judge(release: Release, minor: int) -> ReleasePolicy:
    target = create_target(PythonVersion(text=f'3.{minor}'), [LINUX])
    return ReleasePolicy(release=release, target=target)


def create_release(*wheel_tags: str, requires_python: str = '') -> Release:
    filenames = tuple(f'box-1.0-{tag}.whl' for tag in wheel_tags)
    return Release(name='box', version='1.0', filenames=filenames, requires_python=requires_python)


class TestVersionLimits:
    @given(minor=minors, cap=minors)
    @example(minor=15, cap=15).via('at the cap')
    @example(minor=14, cap=15).via('one below the cap')
    def test_an_upper_limit_blocks_the_versions_from_it_on(self, *, minor: int, cap: int) -> None:
        release = create_release('py3-none-any', requires_python=f'>=3.7,<3.{cap}')
        assert (judge(release, minor).support == 'no') is (minor >= cap)

    @given(minor=minors, patch=st.integers(min_value=0, max_value=20))
    def test_a_patch_level_minimum_does_not_block_its_minor(
        self, *, minor: int, patch: int
    ) -> None:
        release = create_release('py3-none-any', requires_python=f'>=3.{minor}.{patch}')
        assert judge(release, minor).get_blocker() is None


class TestWheels:
    @given(minor=minors)
    def test_a_pure_wheel_supports_the_normal_build(self, *, minor: int) -> None:
        assert judge(create_release('py3-none-any'), minor).support == 'yes'

    @given(built_for=minors, minor=minors)
    def test_a_wheel_for_one_version_supports_only_that_one(
        self, *, built_for: int, minor: int
    ) -> None:
        release = create_release(f'cp3{built_for}-cp3{built_for}-{LINUX}')
        assert (judge(release, minor).support == 'yes') is (built_for == minor)

    @given(minor=minors)
    def test_a_release_with_only_source_has_to_be_built(self, *, minor: int) -> None:
        release = Release(name='box', version='1.0', filenames=('box-1.0.tar.gz',))
        assert judge(release, minor).support == 'source only'

    @given(minor=minors)
    def test_a_release_for_another_platform_is_blocked(self, *, minor: int) -> None:
        release = create_release(f'cp3{minor}-cp3{minor}-win_amd64')
        assert judge(release, minor).support == 'no'

    @given(minor=minors)
    def test_a_private_release_is_unknown_and_not_blocked(self, *, minor: int) -> None:
        policy = judge(Release(name='box', version='1.0', is_indexed=False), minor)
        assert policy.support == 'unknown'
        assert policy.get_blocker() is None


class TestFreeThreading:
    free_threaded_minors = st.integers(min_value=13, max_value=30)
    stable_abi_minors = st.integers(min_value=15, max_value=30)

    @given(minor=free_threaded_minors)
    def test_a_normal_wheel_does_not_support_it(self, *, minor: int) -> None:
        policy = judge(create_release(f'cp3{minor}-cp3{minor}-{LINUX}'), minor)
        assert policy.support == 'yes'
        assert policy.free_threaded_support == 'no'

    @given(minor=free_threaded_minors)
    def test_its_own_wheel_supports_it(self, *, minor: int) -> None:
        release = create_release(
            f'cp3{minor}-cp3{minor}-{LINUX}', f'cp3{minor}-cp3{minor}t-{LINUX}'
        )
        assert judge(release, minor).free_threaded_support == 'yes'

    @given(minor=stable_abi_minors)
    def test_only_the_free_threaded_stable_abi_supports_it(self, *, minor: int) -> None:
        plain = judge(create_release(f'cp315-abi3-{LINUX}'), minor)
        combined = judge(create_release(f'cp315-abi3.abi3t-{LINUX}'), minor)
        assert plain.free_threaded_support == 'no'
        assert combined.free_threaded_support == 'yes'

    @given(minor=free_threaded_minors)
    def test_a_blocked_package_blocks_it_too(self, *, minor: int) -> None:
        release = create_release('py3-none-any', requires_python=f'<3.{minor}')
        assert judge(release, minor).free_threaded_support == 'no'

    @given(minor=st.integers(min_value=9, max_value=12))
    def test_older_versions_have_no_such_build(self, *, minor: int) -> None:
        assert judge(create_release('py3-none-any'), minor).free_threaded_support == 'no such build'
