"""Rate limits: a sliding minute per counter, with the wait until there is room."""

from playground_widgets_server import ratelimit as r


def test_counts_up_to_the_limit_then_says_how_long_to_wait():
    r.buckets.clear()
    assert all(r.wait("k", 3, now=100.0 + i) == 0 for i in range(3))
    assert r.wait("k", 3, now=110.0) == 50.0          # the first hit (t=100) leaves the window at t=160
    assert r.wait("other", 3, now=110.0) == 0         # counters are independent
    assert r.wait("k", 3, now=161.0) == 0             # a minute later there is room again


def test_idle_counters_are_forgotten_past_the_cap(monkeypatch):
    r.buckets.clear()
    monkeypatch.setattr(r, "MAX_KEYS", 2)
    r.wait("a", 5, now=0.0)
    r.wait("b", 5, now=0.0)
    r.wait("c", 5, now=100.0)                         # a and b are idle by now
    assert set(r.buckets) == {"c"}
