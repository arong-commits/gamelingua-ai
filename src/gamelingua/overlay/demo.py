"""Show mock Korean subtitles on the overlay. No AI model and no audio device needed.

Usage:
    python -m gamelingua.overlay.demo                      # repeats until Ctrl+C
    python -m gamelingua.overlay.demo --once               # one pass, then exit
    python -m gamelingua.overlay.demo --list-screens
    python -m gamelingua.overlay.demo --screen 1 --seconds 30 --config overlay.json

Exit: Ctrl+C (or Ctrl+Break) in this console. The overlay itself cannot be clicked.

Exit codes: 0 = normal end, 2 = bad config.
"""
import argparse
import signal
import sys
import threading
from dataclasses import replace

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from gamelingua.config import load_config, validate_config
from gamelingua.overlay.subtitle_manager import SubtitleManager
from gamelingua.overlay.window import OverlayWindow

# (seconds to wait before showing, mock translation)
MOCK_SUBTITLES = [
    (0.5, "적 발견"),
    (2.0, "A 사이트에 적 두 명이 있어요"),
    (7.0, "스파이크가 설치됐어요. 다 같이 B 사이트로 돌아가서 해체합시다"),
    (7.0, "연속 자막 1"),
    (0.3, "연속 자막 2"),
    (0.3, "연속 자막 3"),
    (7.0, "아주 긴 자막입니다. " * 12),
    (7.0, "띄어쓰기없이아주길게이어지는번역문도창밖으로나가지않아야합니다" * 2),
]


def feed(manager, stop: threading.Event, repeat: bool) -> None:
    """Runs on a worker thread, like the translation worker will later."""
    while True:
        for delay, text in MOCK_SUBTITLES:
            if stop.wait(delay):
                return
            manager.submit(text)
        if not repeat:
            return


def describe_screens() -> list:
    primary = QGuiApplication.primaryScreen()
    lines = []
    for i, screen in enumerate(QGuiApplication.screens()):
        g = screen.geometry()
        mark = "*" if screen == primary else " "
        lines.append(f"{mark} [{i}] {screen.name()}  {g.width()}x{g.height()} at "
                     f"({g.x()}, {g.y()}), scale {screen.devicePixelRatio():.2f}")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Subtitle overlay demo (mock data)")
    parser.add_argument("--config", help="path to a JSON config file")
    parser.add_argument("--screen", type=int, help="monitor index (see --list-screens)")
    parser.add_argument("--list-screens", action="store_true", help="list monitors and exit")
    parser.add_argument("--once", action="store_true", help="play the mock subtitles once")
    parser.add_argument("--seconds", type=float, default=0.0, help="exit after this long (0 = no limit)")
    args = parser.parse_args(argv)
    if args.seconds < 0:
        parser.error("--seconds must be >= 0")
    try:
        config = load_config(args.config)
        if args.screen is not None:
            config = replace(config, overlay_screen=args.screen)
            validate_config(config)
    except (OSError, ValueError, TypeError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)    # the overlay hides itself between subtitles
    if args.list_screens:
        print("\n".join(describe_screens()))
        return 0

    window = OverlayWindow(config)
    manager = SubtitleManager(config)
    manager.changed.connect(window.show_subtitles)
    stop = threading.Event()
    feeder = threading.Thread(target=feed, args=(manager, stop, not args.once), daemon=True)

    # Python runs signal handlers only between Python instructions, so wake it up regularly.
    names = [n for n in ("SIGINT", "SIGBREAK", "SIGTERM") if hasattr(signal, n)]
    previous = {n: signal.signal(getattr(signal, n), lambda *_: app.quit()) for n in names}
    ticker = QTimer()

    def tick():
        if args.once and not feeder.is_alive() and not manager.buffer.texts:
            app.quit()

    ticker.timeout.connect(tick)
    ticker.start(200)
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(app.quit)
    if args.seconds:
        deadline.start(int(args.seconds * 1000))

    print("overlay demo running (bottom left of the screen). Press Ctrl+C to quit.", flush=True)
    feeder.start()
    try:
        app.exec()
    finally:
        stop.set()
        feeder.join(timeout=2)
        ticker.stop()
        deadline.stop()
        manager.clear()
        window.close()
        for name, handler in previous.items():
            signal.signal(getattr(signal, name), handler)
    print("overlay closed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
