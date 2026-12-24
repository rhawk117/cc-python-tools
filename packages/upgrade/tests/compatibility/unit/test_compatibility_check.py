"""A project's packages checked together, and the highest version all of them allow."""

from hypothesis import example, given
from hypothesis import strategies as st
from python_agent_tools_core.schemas.version import PythonVersion
from python_upgrade.core.exception import UnresolvedPackagesError
from python_upgrade.schemas.releases import Pin, Release, create_target
from python_upgrade.services.compatibility import CompatibilityCheck
from python_upgrade.services.compatibility_report import CompatibilityReport
from python_upgrade.testing.packages import MemoryIndex, MemoryResolver

FLOOR = PythonVersion(text='3.10')
TARGET = create_target(PythonVersion(text='3.20'), ['manylinux_2_28_x86_64'])


def create_release(pin: Pin, cap: int) -> Release:
    return Release(
        name=pin.name,
        version=pin.version,
        requires_python=f'<3.{cap}',
        filenames=(f'{pin.name}-{pin.version}-py3-none-any.whl',),
    )


def create_check(caps: dict[str, int], unresolved: frozenset[int]) -> CompatibilityCheck:
    pins = {Pin(name=name, version='2.0'): cap for name, cap in caps.items()}
    return CompatibilityCheck(
        resolver=MemoryResolver(pins=tuple(pins), unresolved_minors=unresolved),
        index=MemoryIndex(releases={pin: create_release(pin, cap) for pin, cap in pins.items()}),
    )


class TestHighestAllowedVersion:
    caps = st.dictionaries(
        st.sampled_from(('attrs', 'numpy', 'orjson')), st.integers(min_value=8, max_value=20)
    )
    unresolved = st.frozensets(st.integers(min_value=10, max_value=19))

    @given(caps=caps, unresolved=unresolved)
    @example(caps={'numpy': 11}, unresolved=frozenset()).via('only the floor is left')
    @example(caps={'numpy': 10}, unresolved=frozenset()).via('nothing is left')
    def test_it_is_the_newest_every_package_allows(
        self, *, caps: dict[str, int], unresolved: frozenset[int]
    ) -> None:
        below_every_cap = set(range(10, min((20, *caps.values()))))
        expected = max(below_every_cap - unresolved, default=None)
        highest = create_check(caps, unresolved).find_highest_allowed(TARGET, FLOOR)
        assert (highest and highest.minor) == expected


class TestCheck:
    old = Pin(name='orjson', version='1.0')
    new = Pin(name='orjson', version='2.0')

    def test_a_locked_release_that_is_too_old_is_named_with_its_update(self) -> None:
        check = CompatibilityCheck(
            resolver=MemoryResolver(pins=(self.new,)),
            index=MemoryIndex(
                releases={
                    self.old: create_release(self.old, 20),
                    self.new: create_release(self.new, 21),
                }
            ),
            locked_versions={'orjson': '1.0'},
        )
        packages = check.check(TARGET)
        assert not isinstance(packages, UnresolvedPackagesError)
        report = CompatibilityReport(packages=packages, target=TARGET)
        assert report.is_supported
        assert '- orjson 1.0 does not support 3.20, orjson 2.0 does' in report.render()

    def test_a_target_uv_cannot_resolve_is_returned_as_the_problem(self) -> None:
        check = create_check({}, frozenset({20}))
        assert isinstance(check.check(TARGET), UnresolvedPackagesError)
