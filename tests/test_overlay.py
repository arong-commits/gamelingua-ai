"""Overlay tests on Qt's off-screen platform: nothing appears on the real screen."""
import os
import threading
import time

import pytest

pytest.importorskip("PySide6")
os.environ["QT_QPA_PLATFORM"] = "offscreen"   # must be set before QApplication is created

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QFontMetricsF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gamelingua.config import Config, load_config  # noqa: E402
from gamelingua.overlay import demo  # noqa: E402
from gamelingua.overlay.subtitle_manager import MAX_CHARS, SubtitleBuffer, SubtitleManager  # noqa: E402
from gamelingua.overlay.window import PAD_X, OverlayWindow  # noqa: E402

SCREEN = QRect(0, 0, 1920, 1080)
LONG = "스파이크가 설치됐어요 모두 B 사이트로 돌아가서 해체합시다 " * 5


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def pump(app, until, timeout=3.0):
    """Process Qt events until `until()` is true."""
    deadline = time.monotonic() + timeout
    while not until():
        assert time.monotonic() < deadline, "condition not reached"
        app.processEvents()
        time.sleep(0.005)


def make(app, **settings):
    config = Config(**settings)
    window, manager = OverlayWindow(config), SubtitleManager(config)
    manager.changed.connect(window.show_subtitles)
    return window, manager


@pytest.fixture
def overlay(app):
    window, manager = make(app)
    yield window, manager
    manager.clear()
    window.close()


# ----- pure buffer -----
def test_buffer_expires_after_five_seconds():
    buf = SubtitleBuffer(5.0, 2)
    buf.add("a", now=0.0)
    buf.add("b", now=3.0)
    assert not buf.remove_expired(4.99)
    assert buf.remove_expired(5.0) and buf.texts == ["b"] and buf.next_expiry == 8.0
    assert buf.remove_expired(8.0) and buf.texts == [] and buf.next_expiry is None


def test_buffer_drops_oldest_and_cleans_text():
    buf = SubtitleBuffer(5.0, 2)
    for text in ("a", "b", "c\n d"):
        assert buf.add(text, 0.0)
    assert buf.texts == ["b", "c d"]
    assert not buf.add("  \n ", 0.0)
    buf.add("가" * 1000, 0.0)
    assert len(buf.texts[-1]) == MAX_CHARS


# ----- window -----
def test_default_overlay_settings():
    c = load_config()
    assert (c.overlay_margin_left, c.overlay_margin_bottom) == (20, 120)
    assert (c.overlay_max_width, c.overlay_max_height) == (280, 56)
    assert (c.overlay_background_opacity, c.overlay_font_size, c.overlay_screen) == (0.5, 16, -1)


@pytest.mark.parametrize("bad", [{"overlay_background_opacity": 1.5}, {"overlay_max_width": 10},
                                 {"overlay_font_size": 0}, {"overlay_margin_left": -1},
                                 {"overlay_screen": -2}])
def test_invalid_overlay_settings_are_rejected(tmp_path, bad):
    import json
    path = tmp_path / "c.json"
    path.write_text(json.dumps(bad), "utf-8")
    with pytest.raises(ValueError):
        load_config(path)


def test_window_flags(overlay):
    window, _ = overlay
    flags = window.windowFlags()
    for flag in (Qt.FramelessWindowHint, Qt.WindowStaysOnTopHint, Qt.WindowTransparentForInput,
                 Qt.WindowDoesNotAcceptFocus):
        assert flags & flag
    assert window.windowType() == Qt.Tool
    assert window.testAttribute(Qt.WA_ShowWithoutActivating)
    assert window.testAttribute(Qt.WA_TranslucentBackground)


@pytest.mark.parametrize("texts", [["적 발견"], [LONG], ["붙여쓴긴문장" * 30], ["첫째 줄", "둘째 줄"]])
def test_text_stays_inside_size_limits(overlay, texts):
    window, _ = overlay
    window.show_subtitles(texts)
    assert 1 <= len(window.lines) <= 2
    assert window.width() <= 280 and window.height() <= 56
    metrics = QFontMetricsF(window._font)
    assert all(metrics.horizontalAdvance(s) <= window.width() - 2 * PAD_X + 1 for s in window.lines)


def test_long_text_ends_with_ellipsis(overlay):
    window, _ = overlay
    window.show_subtitles([LONG])
    assert len(window.lines) == 2 and window.lines[-1].endswith("…")


def test_width_follows_text_length(overlay):
    window, _ = overlay
    window.show_subtitles(["네"])
    short = window.width()
    window.show_subtitles(["A 사이트에 적이 있어요"])
    assert short < window.width() <= 280


def test_older_subtitle_is_left_out_when_newest_needs_both_lines(overlay):
    window, _ = overlay
    window.show_subtitles(["오래된 자막", LONG])
    assert "오래된 자막" not in window.lines and len(window.lines) == 2


@pytest.mark.parametrize("screen", [SCREEN, QRect(-2560, 200, 2560, 1440)])
def test_bottom_left_position_on_any_monitor(overlay, screen):
    window, _ = overlay
    rect = window.geometry_for(["첫째 줄", "둘째 줄"], screen)
    assert rect.x() == screen.x() + 20
    assert rect.y() + rect.height() == screen.y() + screen.height() - 120


def test_position_is_kept_on_a_tiny_screen(app):
    window, _ = make(app, overlay_margin_left=5000, overlay_margin_bottom=5000)
    screen = QRect(0, 0, 800, 600)
    assert screen.contains(window.geometry_for(["자막"], screen))


def test_settings_change_size_and_line_count(app):
    big, _ = make(app, overlay_font_size=32)
    assert big.max_lines == 1                         # two 32px lines do not fit in 56px
    roomy, _ = make(app, overlay_font_size=32, overlay_max_height=120, overlay_max_width=500)
    assert roomy.max_lines == 2


def test_missing_monitor_falls_back_to_primary(app, caplog):
    window, _ = make(app, overlay_screen=9)
    assert window.target_screen() == app.primaryScreen()
    assert "monitor 9 not found" in caplog.text


# ----- manager + window -----
def test_hidden_until_a_subtitle_arrives_then_hides_after_expiry(app):
    window, manager = make(app, subtitle_seconds=0.3)
    assert not window.isVisible()
    started = time.monotonic()
    manager.submit("적 발견")
    pump(app, window.isVisible)
    pump(app, lambda: not window.isVisible())
    assert 0.29 <= time.monotonic() - started < 1.0
    assert not manager._timer.isActive()


def test_submit_from_worker_threads_updates_in_ui_thread(app, overlay):
    window, manager = overlay
    seen = []
    manager.changed.connect(lambda texts: seen.append(threading.current_thread()))
    workers = [threading.Thread(target=manager.submit, args=(f"자막 {i}",)) for i in range(20)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert seen == []                                  # nothing ran on the worker threads
    pump(app, lambda: len(window.lines) == 2)
    assert set(seen) == {threading.main_thread()}


def test_waiting_subtitles_are_bounded_while_the_ui_is_busy(app, overlay):
    window, manager = overlay
    changes = []
    manager.changed.connect(changes.append)
    worker = threading.Thread(target=lambda: [manager.submit(f"자막 {i}") for i in range(1000)])
    worker.start()
    worker.join()                                      # the UI processes no events meanwhile
    assert len(manager._pending) == 2 and manager.replaced_count == 998
    pump(app, lambda: bool(changes))
    app.processEvents()
    assert changes == [["자막 998", "자막 999"]]        # one wake-up, not 1000


def test_submit_after_close_is_ignored(app):
    window, manager = make(app)
    manager.submit("마지막 자막")
    manager.close()
    manager.submit("늦게 도착한 자막")
    app.processEvents()
    assert manager.buffer.texts == [] and not window.isVisible()


def test_continuous_input_keeps_the_newest(app, overlay):
    window, manager = overlay
    for i in range(100):
        manager.submit(f"자막 {i}")
    pump(app, lambda: manager.buffer.texts == ["자막 98", "자막 99"])
    assert window.lines == ["자막 98", "자막 99"]


def test_no_repaint_while_nothing_changes(app, overlay):
    window, manager = overlay
    manager.submit("가만히 있는 자막")
    pump(app, lambda: window.paint_count >= 1)
    settled = time.monotonic() + 0.1               # showing a window may paint more than once
    pump(app, lambda: time.monotonic() >= settled)
    count = window.paint_count
    end = time.monotonic() + 0.4
    pump(app, lambda: time.monotonic() >= end)
    assert window.paint_count == count


def test_subtitle_text_is_not_logged(app, overlay, caplog):
    caplog.set_level("DEBUG")
    window, manager = overlay
    manager.submit("비밀 자막")
    pump(app, window.isVisible)
    assert "비밀" not in caplog.text


# ----- demo -----
def test_demo_runs_once_and_exits(app, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(demo, "MOCK_SUBTITLES", [(0.05, "하나"), (0.05, "둘")])
    config = tmp_path / "c.json"
    config.write_text('{"subtitle_seconds": 0.2}', "utf-8")
    assert demo.main(["--once", "--seconds", "10", "--config", str(config)]) == 0
    assert "overlay closed" in capsys.readouterr().out


def test_demo_lists_screens_and_rejects_bad_config(app, capsys):
    assert demo.main(["--list-screens"]) == 0
    assert "[0]" in capsys.readouterr().out
    assert demo.main(["--screen", "-5"]) == 2
