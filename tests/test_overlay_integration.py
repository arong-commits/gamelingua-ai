"""AI pipeline -> overlay, with a fake audio device, fake models and Qt's off-screen platform."""
import json
import os
import signal
import threading
import time

import pytest

pytest.importorskip("PySide6")
os.environ["QT_QPA_PLATFORM"] = "offscreen"   # must be set before QApplication is created

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gamelingua.integration import live_cli, overlay_cli  # noqa: E402
from gamelingua.overlay.window import OverlayWindow  # noqa: E402
from tests.test_integration import fake_recognizer, fake_translator  # noqa: E402
from tests.test_live import cli_env  # noqa: E402,F401  (fixture: fake device, models, logs)


@pytest.fixture
def run(cli_env, monkeypatch):                      # noqa: F811
    """Run the overlay entry point and record what the window was asked to show."""
    args, folder = cli_env
    app = QApplication.instance() or QApplication([])
    shown = []                                      # (texts, thread, window visible afterwards)
    original = OverlayWindow.show_subtitles

    def record(self, texts):
        original(self, texts)
        shown.append((list(texts), threading.current_thread(), self.isVisible()))

    monkeypatch.setattr(OverlayWindow, "show_subtitles", record)

    def start(*extra, texts=("hello team", "go"), translate=lambda t: f"번역 {t}",
              subtitle_seconds=0.4):
        config = json.loads((folder / "config.json").read_text("utf-8"))
        config["subtitle_seconds"] = subtitle_seconds
        (folder / "config.json").write_text(json.dumps(config), "utf-8")
        monkeypatch.setattr(live_cli, "Recognizer", lambda c: fake_recognizer(list(texts), c)[0])
        monkeypatch.setattr(live_cli, "Translator", lambda c: fake_translator(translate, c)[0])
        return overlay_cli.main(args + list(extra))

    start.shown, start.folder, start.app = shown, folder, app
    return start


def visible_texts(shown):
    return [texts for texts, _, visible in shown if visible]


def test_korean_translations_reach_the_overlay_on_the_ui_thread(run, capsys):
    assert run("--seconds", "3.6") == 0
    assert visible_texts(run.shown)[0] == ["번역 hello team"]
    assert any("번역 go" in texts for texts in visible_texts(run.shown))
    everything = " ".join(t for texts, _, _ in run.shown for t in texts)
    assert "EN:" not in everything and "KO:" not in everything          # Korean text only
    assert all(thread is threading.main_thread() for _, thread, _ in run.shown)
    assert run.shown[-1][0] == [] and not run.shown[-1][2]             # hidden at the end
    out = capsys.readouterr().out
    assert "EN: hello team" in out and "KO: 번역 go" in out             # terminal unchanged
    assert "overlay: subtitles shown 2" in out
    assert "번역" not in (run.folder / "logs" / "app.log").read_text("utf-8")


def test_ui_stays_responsive_while_translation_is_slow(run):
    beats = []
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: beats.append(time.perf_counter()))
    heartbeat.start(20)

    def slow(text):
        time.sleep(1.0)
        return "느린 번역"

    try:
        assert run("--seconds", "3.6", translate=slow) == 0
    finally:
        heartbeat.stop()
    assert len(beats) > 100 and max(b - a for a, b in zip(beats, beats[1:])) < 0.3


def test_failed_translation_is_not_shown(run):
    def flaky(text):
        if text == "hello team":
            raise RuntimeError("boom")
        return "두 번째"

    assert run("--seconds", "3.6", translate=flaky) == 0
    assert visible_texts(run.shown) == [["두 번째"]]


def test_silence_never_shows_the_overlay(run, monkeypatch):
    from tests.test_live import PlayingPyAudio
    fake = PlayingPyAudio([(1.0, False)])
    monkeypatch.setattr("gamelingua.audio.capture._load_pyaudio", lambda: fake)
    assert run("--seconds", "1.0", texts=()) == 0
    assert visible_texts(run.shown) == [] and fake.stream.closed


def test_ctrl_c_stops_capture_and_closes_the_overlay(run):
    QTimer.singleShot(1800, lambda: signal.raise_signal(signal.SIGINT))
    started = time.monotonic()
    assert run(subtitle_seconds=30) == 0                  # no --seconds: only Ctrl+C ends it
    assert time.monotonic() - started < 6                 # does not wait for the 30s subtitle
    assert not run.shown[-1][2]
    assert not any(t.name in ("pipeline", "stt", "translation") and t.is_alive()
                   for t in threading.enumerate())


def test_unknown_device_exits_with_error(run, capsys):
    assert run("--device", "nothing") == 1
    assert "not found" in capsys.readouterr().err and run.shown[-1][0] == []


def test_unexpected_pipeline_error_closes_the_ui(run, monkeypatch, capsys):
    def broken(*args, **kwargs):
        raise RuntimeError("secret speech")

    monkeypatch.setattr(live_cli, "run_live", broken)
    assert run() == 1
    captured = capsys.readouterr()
    assert "pipeline failed (RuntimeError)" in captured.err and "secret" not in captured.err


def test_ui_failure_still_stops_the_pipeline(run, monkeypatch):
    class Boom(Exception):
        pass

    def exec_then_fail():
        end = time.monotonic() + 1.0
        while time.monotonic() < end:
            run.app.processEvents()
            time.sleep(0.01)
        raise Boom()

    monkeypatch.setattr(QApplication, "exec", lambda *_: exec_then_fail())
    with pytest.raises(Boom):
        run()
    assert not any(t.name in ("pipeline", "stt", "translation") and t.is_alive()
                   for t in threading.enumerate())
