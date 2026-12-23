from itertools import pairwise

from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.services.suites.measurement import spread_evenly

sizes = st.integers(min_value=0, max_value=300)
limits = st.integers(min_value=1, max_value=100)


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
