"""Limity żądań (przegląd bezpieczeństwa, Z-2): ekspert, wywołania Azure OpenAI i /api/token."""

from services.rate_limit import RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_limit_then_blocks():
    limiter = RateLimiter(limit=3, window_seconds=3600, clock=FakeClock())
    assert [limiter.hit("u-1") for _ in range(4)] == [True, True, True, False]


def test_window_slides_and_frees_slots():
    clock = FakeClock()
    limiter = RateLimiter(limit=2, window_seconds=60, clock=clock)
    assert limiter.hit("u-1")
    clock.now += 30
    assert limiter.hit("u-1")
    assert not limiter.hit("u-1")
    assert limiter.retry_after("u-1") == 30
    clock.now += 30  # pierwsze trafienie wypada z okna
    assert limiter.hit("u-1")
    assert not limiter.hit("u-1")


def test_keys_are_independent():
    limiter = RateLimiter(limit=1, window_seconds=60, clock=FakeClock())
    assert limiter.hit("u-1") and limiter.hit("u-2")
    assert not limiter.hit("u-1")


def test_rejected_hits_do_not_extend_the_block():
    clock = FakeClock()
    limiter = RateLimiter(limit=1, window_seconds=60, clock=clock)
    assert limiter.hit("u-1")
    for _ in range(5):
        clock.now += 10
        assert not limiter.hit("u-1")
    clock.now += 10
    assert limiter.hit("u-1")


def test_limit_zero_disables_limiting():
    limiter = RateLimiter(limit=0, window_seconds=60, clock=FakeClock())
    assert all(limiter.hit("u-1") for _ in range(1000))
    assert limiter.retry_after("u-1") == 0


def test_expired_keys_are_pruned_to_bound_memory():
    clock = FakeClock()
    limiter = RateLimiter(limit=1, window_seconds=60, clock=clock, max_keys=10)
    for n in range(10):
        limiter.hit(f"ip-{n}")
    clock.now += 61
    limiter.hit("nowy")
    assert limiter.tracked_keys() == 1
