import threading
import time

from gamelingua.main import build_pipeline, main
from gamelingua.config import Config
from gamelingua.pipeline import Pipeline
from gamelingua.utils.queue_utils import BoundedQueue


def test_workers_stop_on_stop():
    p = Pipeline(join_timeout=2.0)
    q_in, q_out = BoundedQueue("in", 5), BoundedQueue("out", 5)
    p.add_queue(q_in)
    p.add_worker("w", lambda x: x * 2, q_in, q_out)
    p.start()
    q_in.put(21)
    assert q_out.get(timeout=2) == 42
    start = time.time()
    p.stop()
    assert time.time() - start < 2.0
    assert not any(w.is_alive() for w in p.workers)


def test_error_in_one_item_does_not_kill_worker():
    def process(x):
        if x == "bad":
            raise RuntimeError("boom")
        return x

    p = Pipeline()
    q_in, q_out = BoundedQueue("in", 5), BoundedQueue("out", 5)
    worker = p.add_worker("w", process, q_in, q_out)
    p.start()
    q_in.put("bad")
    q_in.put("good")
    assert q_out.get(timeout=2) == "good"
    assert worker.error_count == 1
    p.stop()


def test_stop_logs_queue_drop_summary(caplog):
    p = Pipeline()
    q = p.add_queue(BoundedQueue("audio_queue", 1))
    q.put(1)
    q.put(2)
    with caplog.at_level("INFO"):
        p.stop()
    assert "audio_queue" in caplog.text and "total dropped: 1" in caplog.text


def test_build_pipeline_uses_config_sizes():
    p = build_pipeline(Config(speech_queue_size=4))
    assert [q.name for q in p.queues] == ["audio_queue", "speech_queue", "text_queue"]
    assert p.queues[1]._queue.maxsize == 4


def test_main_exits_cleanly_when_stop_requested(tmp_path):
    """main() runs until Ctrl+C; here we emulate it with SIGINT from another thread."""
    import signal

    cfg = tmp_path / "c.json"
    cfg.write_text(f'{{"log_dir": "{(tmp_path / "logs").as_posix()}"}}', encoding="utf-8")
    old = signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM)
    # raise_signal, not os.kill: on Windows os.kill(pid, SIGINT) terminates the whole process
    threading.Timer(0.5, signal.raise_signal, args=(signal.SIGINT,)).start()
    try:
        assert main([str(cfg)]) == 0
    finally:  # main() replaces signal handlers; restore them for other tests
        signal.signal(signal.SIGINT, old[0])
        signal.signal(signal.SIGTERM, old[1])
    assert (tmp_path / "logs" / "app.log").exists()


def test_main_returns_2_on_bad_config(tmp_path):
    assert main([str(tmp_path / "missing.json")]) == 2
