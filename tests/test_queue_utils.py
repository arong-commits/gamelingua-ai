import queue

import pytest

from gamelingua.utils.queue_utils import BoundedQueue


def test_never_exceeds_maxsize():
    q = BoundedQueue("t", 3)
    for i in range(100):
        q.put(i)
    assert q.qsize() == 3


def test_drops_oldest_and_keeps_newest():
    q = BoundedQueue("t", 3)
    for i in range(5):  # 0,1 are dropped
        q.put(i)
    assert [q.get(), q.get(), q.get()] == [2, 3, 4]


def test_dropped_count_and_return_value():
    q = BoundedQueue("t", 2)
    assert q.put("a") is False
    assert q.put("b") is False
    assert q.put("c") is True
    assert q.dropped_count == 1


def test_drop_is_logged(caplog):
    q = BoundedQueue("speech_queue", 1)
    q.put(1)
    with caplog.at_level("WARNING"):
        q.put(2)
    assert "speech_queue" in caplog.text


def test_get_times_out_when_empty():
    with pytest.raises(queue.Empty):
        BoundedQueue("t", 1).get(timeout=0.01)


def test_invalid_maxsize():
    with pytest.raises(ValueError):
        BoundedQueue("t", 0)
