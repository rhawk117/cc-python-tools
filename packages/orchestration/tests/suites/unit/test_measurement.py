from itertools import pairwise

from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.services.suites.measurement import describe_missed, spread_evenly
from worker_orchestration.testing.measured_suites import MEASURED_MODULE, create_measured_suite

sizes = st.integers(min_value=0, max_value=300)
limits = st.integers(min_value=1, max_value=100)


@given(
    caught=st.frozensets(st.sampled_from(('line 1: a', 'line 2: b'))),
    missed=st.frozensets(st.sampled_from(('line 3: c', 'line 4: d'))),
)
def test_only_the_missed_faults_are_described(
    *, caught: frozenset[str], missed: frozenset[str]
) -> None:
    described = set(describe_missed(create_measured_suite(caught, missed)))
    assert described == {f'- {MEASURED_MODULE} {label}' for label in missed}


class TestSpreadEvenly:
    @given(size=sizes, limit=limits)
    @example(size=5, limit=5).via('at-limit')
    def test_the_sample_is_as_large_as_allowed(self, *, size: int, limit: int) -> None:
        assert len(spread_evenly(range(size), limit)) == min(size, limit)

    @given(size=sizes, limit=limits)
    def test_the_sample_keeps_the_order_and_repeats_nothing(self, *, size: int, limit: int) -> None:
        sample = spread_evenly(range(size), limit)
        assert not [pair for pair in pairwise(sample) if pair[0] >= pair[1]]

    @given(
        size=st.integers(min_value=100, max_value=300), limit=st.integers(min_value=2, max_value=50)
    )
    def test_the_sample_reaches_the_second_half(self, *, size: int, limit: int) -> None:
        assert max(spread_evenly(range(size), limit)) >= size // 2
