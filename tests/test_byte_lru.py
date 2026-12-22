from src.shared.byte_lru import ByteLru


def test_keeps_the_recent_within_the_budget():
    cache = ByteLru(10)
    cache.put("a", 1, 4)
    cache.put("b", 2, 4)
    assert cache.get("a") == 1
    cache.put("c", 3, 4)
    assert [cache.get(k) for k in "abc"] == [1, None, 3]
    cache.put("huge", 4, 11)
    assert cache.get("huge") is None and cache.get("a") == 1


def test_replacing_does_not_count_twice():
    cache = ByteLru(10)
    for _ in range(5):
        cache.put("a", 1, 6)
    cache.put("b", 2, 4)
    assert cache.get("a") == 1 and cache.get("b") == 2
