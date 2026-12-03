"""Live translation with the subtitle overlay.

Usage:
    python -m gamelingua.integration.overlay_cli                      # until Ctrl+C
    python -m gamelingua.integration.overlay_cli --device 10 --screen 1 --seconds 30
    python -m gamelingua.integration.overlay_cli --list | --list-screens

    main thread     : Qt event loop, overlay window, subtitle timers
    pipeline thread : live_cli.run_session (model loading, capture, VAD)
    worker threads  : STT, translation -> SubtitleManager.submit(Korean text)

The terminal shows the same results as live_cli; the overlay shows the Korean text only.
Exit codes: 0 = normal end, 1 = model / capture error or unfinished work, 2 = bad config.
"""
import logging
import sys
import threading
import time
from dataclasses import replace

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from gamelingua.audio.capture import CaptureError
from gamelingua.config import validate_config
from gamelingua.integration import live_cli
from gamelingua.overlay.demo import describe_screens
from gamelingua.overlay.subtitle_manager import SubtitleManager
from gamelingua.overlay.window import OverlayWindow

logger = logging.getLogger(__name__)

TICK_MS = 100              # Ctrl+C reaction and UI responsiveness probe
SHUTDOWN_SECONDS = 40.0    # longest wait for the pipeline thread if the UI ends first


def run_with_overlay(args, config, stop, abort) -> int:
    """Run the pipeline in a thread and the overlay in this (main) thread."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)    # the overlay hides itself between subtitles
    window = OverlayWindow(config)
    manager = SubtitleManager(config)
    manager.changed.connect(window.show_subtitles)
    outcome = {"code": 1}
    listening = threading.Event()

    def pipeline():
        try:
            outcome["code"] = live_cli.run_session(
                args, config, stop, abort,
                on_translation=lambda segment: manager.submit(segment.translated_text),
                on_listening=listening.set)
        except (CaptureError, OSError) as e:     # e.g. unknown output device
            print(f"error: {e}", file=sys.stderr)
        except Exception as e:
            # Only the class name: a message could contain recognized speech.
            logger.error("pipeline failed (%s)", type(e).__name__)
            print(f"error: pipeline failed ({type(e).__name__})", file=sys.stderr)

    worker = threading.Thread(target=pipeline, name="pipeline", daemon=True)
    ui = {"last": None, "loading": 0.0, "listening": 0.0}   # largest timer delay per phase

    def tick():
        # Python runs signal handlers between instructions, so this timer also serves Ctrl+C.
        now = time.perf_counter()
        if ui["last"] is not None:
            phase = "listening" if listening.is_set() else "loading"
            ui[phase] = max(ui[phase], now - ui["last"] - TICK_MS / 1000)
        ui["last"] = now
        if worker.is_alive():
            return
        # After Ctrl+C or an error leave at once; otherwise let the last subtitle expire.
        if stop.is_set() or outcome["code"] != 0 or not manager.buffer.texts:
            app.quit()

    ticker = QTimer()
    ticker.timeout.connect(tick)
    ticker.start(TICK_MS)
    worker.start()
    try:
        app.exec()
    finally:
        if worker.is_alive():           # the UI ended first: stop capture and workers
            stop.set()
            abort.set()
            worker.join(timeout=SHUTDOWN_SECONDS)
        ticker.stop()
        manager.close()
        window.close()
        app.processEvents()
    average = manager.delivery_total_seconds / manager.delivered_count if manager.delivered_count else 0.0
    print(f"overlay: subtitles shown {manager.delivered_count}, replaced before display "
          f"{manager.replaced_count}, delivery to UI avg {1000 * average:.1f}ms, "
          f"max {1000 * manager.delivery_max_seconds:.1f}ms; "
          f"UI timer max delay: loading {1000 * ui['loading']:.0f}ms, "
          f"listening {1000 * ui['listening']:.0f}ms", flush=True)
    return outcome["code"]


def main(argv=None) -> int:
    parser = live_cli.build_parser("Live system audio (English) -> Korean subtitle overlay")
    parser.add_argument("--screen", type=int, help="monitor index (see --list-screens)")
    parser.add_argument("--list-screens", action="store_true", help="list monitors and exit")
    args = parser.parse_args(argv)
    if args.seconds < 0:
        parser.error("--seconds must be >= 0")
    try:
        config = live_cli.load_session_config(args)
        if args.screen is not None:
            config = replace(config, overlay_screen=args.screen)
            validate_config(config)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    live_cli.prepare_process(args, config)
    if args.list:
        return live_cli.list_devices()
    if args.list_screens:
        app = QApplication.instance() or QApplication(sys.argv[:1])  # keep a reference
        print("\n".join(describe_screens()))
        return 0
    stop, abort = threading.Event(), threading.Event()
    with live_cli.stop_signals(stop, abort):
        return run_with_overlay(args, config, stop, abort)


if __name__ == "__main__":
    sys.exit(main())
