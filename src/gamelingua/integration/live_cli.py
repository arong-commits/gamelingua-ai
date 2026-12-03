"""CLI: translate the English audio that Windows is playing into Korean, live.

Usage:
    python -m gamelingua.integration.live_cli --list
    python -m gamelingua.integration.live_cli                    # default output, until Ctrl+C
    python -m gamelingua.integration.live_cli --device 10 --seconds 30

Ctrl+C stops the capture and finishes pending utterances; a second Ctrl+C skips them.
Recognized and translated text is printed to the screen only (never saved or logged).

Exit codes: 0 = normal end, 1 = model / capture error or unfinished work, 2 = bad config.
"""
import argparse
import logging
import os
import signal
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import replace

from gamelingua.audio.capture import (CaptureError, list_loopback_devices, select_device)
from gamelingua.audio.capture_cli import memory_mb
from gamelingua.audio.vad import SileroClassifier
from gamelingua.config import load_config, validate_config
from gamelingua.integration.live import run_live
from gamelingua.integration.stream import EMPTY, OK, STT_FAILED, TRANSLATION_FAILED
from gamelingua.stt.recognizer import Recognizer
from gamelingua.translation.translator import Translator
from gamelingua.utils.logger import setup_logging

logger = logging.getLogger(__name__)

_print_lock = threading.Lock()   # both worker threads may print


def format_segment(segment) -> str:
    lines = [f"[{segment.start_time:7.2f}s - {segment.end_time:7.2f}s]"]
    if segment.status == EMPTY:
        lines.append("  (no words recognized)")
    elif segment.status == STT_FAILED:
        lines.append(f"  (speech recognition failed: {segment.error})")
    else:
        lines.append(f"  EN: {segment.source_text}")
        if segment.status == OK:
            lines.append(f"  KO: {segment.translated_text}")
        else:
            lines.append(f"  KO: (translation failed: {segment.error})")
    latency = segment.latency_seconds
    lines.append(
        f"  time: VAD wait {segment.vad_wait_seconds or 0:.2f}s, "
        f"queue {segment.speech_wait_seconds:.2f}+{segment.text_wait_seconds:.2f}s, "
        f"STT {segment.stt_seconds:.2f}s, translation {segment.translation_seconds:.2f}s, "
        f"end of speech -> output {'n/a' if latency is None else f'{latency:.2f}s'}")
    return "\n".join(lines)


def _print_segment(segment) -> None:
    try:
        with _print_lock:
            print(format_segment(segment), flush=True)
    except (OSError, ValueError) as e:  # e.g. closed pipe; the message may contain speech
        logger.error("cannot print a result (%s)", type(e).__name__)


def _avg_max(values) -> str:
    return f"avg {sum(values) / len(values):.2f}s, max {max(values):.2f}s" if values else "n/a"


def format_summary(result, wall: float, cpu: float, memory_start, memory_end) -> str:
    run, capture, segments = result.run, result.capture, result.run.segments
    stats = run.stats
    translated = [s for s in segments if s.status == OK]
    recognized = [s for s in segments if s.status != STT_FAILED]
    lost = run.speech_dropped + run.text_dropped + run.unfinished
    lines = [
        "summary",
        f"  audio {result.audio_seconds:.1f}s, utterances {stats.utterances}: "
        f"translated {run.count(OK)}, no words {run.count(EMPTY)}, "
        f"STT failed {run.count(STT_FAILED)}, translation failed {run.count(TRANSLATION_FAILED)}",
        f"  lost utterances {lost}: speech queue overflow {run.speech_dropped}, "
        f"text queue overflow {run.text_dropped}, unfinished at exit {run.unfinished}",
        f"  queue peak: audio {capture.queue_peak} blocks, speech {run.speech_peak}, "
        f"text {run.text_peak}",
        f"  capture: blocks received {capture.blocks_received}, dropped {capture.blocks_dropped} "
        f"({capture.lost_seconds:.2f}s lost), driver overflows {capture.input_overflows}",
        f"  time axis: silence filled {capture.silence_seconds:.2f}s, "
        f"late overlap {capture.overlap_seconds:.3f}s, skipped {capture.skipped_seconds:.2f}s",
        f"  VAD: model blocks {result.vad_classified}, silent blocks skipped {result.vad_skipped}, "
        f"model time {stats.vad_seconds:.2f}s, too short {stats.discarded_short}, "
        f"forced splits {stats.forced_splits}",
        "latency",
        f"  VAD wait             : {_avg_max([s.vad_wait_seconds for s in segments if s.vad_wait_seconds is not None])}",
        f"  speech queue wait    : {_avg_max([s.speech_wait_seconds for s in segments])}",
        f"  STT                  : {_avg_max([s.stt_seconds for s in recognized])}",
        f"  text queue wait      : {_avg_max([s.text_wait_seconds for s in translated])}",
        f"  translation          : {_avg_max([s.translation_seconds for s in translated])}",
        f"  end of speech->output: {_avg_max([s.latency_seconds for s in translated if s.latency_seconds is not None])}",
    ]
    usage = f"resources: cpu {100 * cpu / max(wall, 1e-9):.1f}% of one core over {wall:.1f}s"
    if memory_start and memory_end:
        usage += (f"; memory after loading {memory_start[0]:.0f} MB, end {memory_end[0]:.0f} MB, "
                  f"peak {memory_end[1]:.0f} MB")
    lines.append(usage)
    return "\n".join(lines)


def run_session(args, config, stop, abort, on_translation=None, on_listening=None) -> int:
    """Load the models and translate until `stop` is set. Return the exit code.

    `on_translation(segment)` is called from a worker thread for every translated utterance
    (the overlay uses it); results are printed to the terminal either way. `on_listening()`
    is called once, when the capture has started.
    """
    def on_segment(segment):
        if on_translation is not None and segment.status == OK:
            on_translation(segment)
        _print_segment(segment)

    # Check the device first: a typo should not cost a model load.
    select_device(list_loopback_devices(), args.device)

    print("loading models...", flush=True)
    start = time.perf_counter()
    recognizer, translator = Recognizer(config), Translator(config)
    try:
        recognizer.load_model()
        translator.load_model()
        classifier = SileroClassifier(config.vad_warmup_frames)
    except Exception as e:  # any library error while loading means we cannot start
        print(f"error: cannot load the models: {e}", file=sys.stderr)
        return 1
    print(f"models loaded in {time.perf_counter() - start:.2f}s", flush=True)
    if stop.is_set():
        return 0

    usage = {}

    def started(device):
        usage.update(wall=time.monotonic(), cpu=time.process_time(), memory=memory_mb())
        if on_listening is not None:
            on_listening()
        print(f"listening: [{device.index}] {device.name} ({device.sample_rate} Hz). "
              "Press Ctrl+C to stop.", flush=True)

    def stopped():
        print("capture stopped; finishing pending utterances (Ctrl+C again to skip)...", flush=True)

    result = run_live(config, recognizer, translator, device=args.device,
                      duration=args.seconds or None, stop_event=stop, abort_event=abort,
                      classifier=classifier, on_segment=on_segment,
                      on_capture_start=started, on_capture_stop=stopped)
    if usage:
        wall, cpu = time.monotonic() - usage["wall"], time.process_time() - usage["cpu"]
        with _print_lock:
            print(format_summary(result, wall, cpu, usage["memory"], memory_mb()), flush=True)
    if result.capture_error:
        print(f"error: {result.capture_error}", file=sys.stderr)
        return 1
    if result.run.timed_out or result.run.aborted and result.run.unfinished:
        print("error: some utterances were not finished", file=sys.stderr)
        return 1
    return 0


def build_parser(description: str) -> argparse.ArgumentParser:
    """Options shared by the terminal CLI and the overlay entry point."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--list", action="store_true", help="list output (loopback) devices")
    parser.add_argument("--device", help="device index or part of its name (default: default output)")
    parser.add_argument("--seconds", type=float, default=0.0, help="0 = until Ctrl+C (default)")
    parser.add_argument("--config", help="path to a JSON config file")
    parser.add_argument("--model", help="override the STT model name or folder")
    parser.add_argument("--model-dir", help="override the translation model folder")
    parser.add_argument("--threads", type=int, help="number of CPU threads for translation")
    parser.add_argument("--no-glossary", action="store_true", help="disable Valorant term rewriting")
    parser.add_argument("--verbose", action="store_true", help="show INFO logs on the console")
    return parser


def load_session_config(args):
    """Config file plus command line overrides. Raises OSError / ValueError."""
    config = load_config(args.config)
    overrides = {name: value for name, value in (
        ("stt_model", args.model), ("translation_model_dir", args.model_dir),
        ("translation_cpu_threads", args.threads)) if value is not None}
    if args.no_glossary:
        overrides["translation_use_glossary"] = False
    config = replace(config, **overrides)
    validate_config(config)
    return config


def prepare_process(args, config) -> None:
    """Offline mode, console encoding and logging."""
    # Never download a model during a live run (must be set before huggingface_hub is imported).
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    # Windows consoles/pipes may use cp949: replace unprintable characters instead of crashing.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    setup_logging(config.log_dir, config.log_level)
    if not args.verbose:   # keep INFO in the log file only, so results stay readable
        for handler in logging.getLogger().handlers:
            if not isinstance(handler, logging.FileHandler):
                handler.setLevel(logging.WARNING)


@contextmanager
def stop_signals(stop, abort):
    """First Ctrl+C sets `stop` (finish pending work), the second one sets `abort`."""
    def on_signal(*_):
        (abort if stop.is_set() else stop).set()

    names = [n for n in ("SIGINT", "SIGBREAK") if hasattr(signal, n)]
    previous = {n: signal.signal(getattr(signal, n), on_signal) for n in names}
    try:
        yield
    finally:
        for name, handler in previous.items():
            signal.signal(getattr(signal, name), handler)


def list_devices() -> int:
    try:
        for d in list_loopback_devices():
            mark = "*" if d.is_default else " "
            print(f"{mark} [{d.index}] {d.name}  ({d.sample_rate} Hz, {d.channels} ch)")
    except (CaptureError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def main(argv=None) -> int:
    parser = build_parser("Live system audio (English) -> Korean text")
    args = parser.parse_args(argv)
    if args.seconds < 0:
        parser.error("--seconds must be >= 0")
    try:
        config = load_session_config(args)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    prepare_process(args, config)
    stop, abort = threading.Event(), threading.Event()
    with stop_signals(stop, abort):
        if args.list:
            return list_devices()
        try:
            return run_session(args, config, stop, abort)
        except (CaptureError, OSError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1


if __name__ == "__main__":
    sys.exit(main())
