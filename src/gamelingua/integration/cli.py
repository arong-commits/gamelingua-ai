"""CLI: English WAV file -> English text and Korean translation.

Usage: python -m gamelingua.integration.cli sample.wav               # as fast as possible
       python -m gamelingua.integration.cli sample.wav --realtime    # simulate live input

Exit codes: 0 = every utterance with words was translated, 1 = nothing recognized, a failure or
lost audio, 2 = bad config.
"""
import argparse
import sys
import time
from dataclasses import replace
from pathlib import Path

from gamelingua.audio.preprocess import AudioError, iter_wav_chunks
from gamelingua.config import load_config, validate_config
from gamelingua.integration.stream import EMPTY, OK, STT_FAILED, translate_stream
from gamelingua.stt.recognizer import Recognizer, SttError
from gamelingua.translation.errors import TranslationError
from gamelingua.translation.translator import Translator
from gamelingua.utils.logger import setup_logging


def _print_segment(segment) -> None:
    """Show one utterance on the screen (stdout only, never the log file)."""
    print(f"[{segment.start_time:6.2f}s - {segment.end_time:6.2f}s]")
    if segment.status == EMPTY:
        print("  (no words recognized)")
    elif segment.status == STT_FAILED:
        print(f"  (speech recognition failed: {segment.error})")
    else:
        print(f"  EN: {segment.source_text}")
        if segment.status == OK:
            print(f"  KO: {segment.translated_text}")
        else:
            print(f"  KO: (translation failed: {segment.error})")
    print(f"  time: STT {segment.stt_seconds:.2f}s, translation {segment.translation_seconds:.2f}s, "
          f"total {segment.total_seconds:.2f}s", flush=True)


def _print_summary(result, load_seconds: float) -> None:
    stt = sum(s.stt_seconds for s in result.segments)
    translation = sum(s.translation_seconds for s in result.segments)
    print(f"summary: utterances={result.stats.utterances}, translated={result.count(OK)}, "
          f"dropped={result.speech_dropped + result.text_dropped}")
    print(f"time: model loading {load_seconds:.2f}s, STT sum {stt:.2f}s, "
          f"translation sum {translation:.2f}s, whole stream {result.elapsed_seconds:.2f}s")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="English speech (WAV) -> Korean translation")
    parser.add_argument("wav", help="path to a WAV file with English speech")
    parser.add_argument("--config", help="path to a JSON config file")
    parser.add_argument("--realtime", action="store_true",
                        help="simulate live input: feed audio at real-time speed with live queue limits")
    parser.add_argument("--model", help="override the STT model name or folder")
    parser.add_argument("--model-dir", help="override the translation model folder")
    parser.add_argument("--threads", type=int, help="number of CPU threads for translation")
    parser.add_argument("--no-glossary", action="store_true", help="disable Valorant term rewriting")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        overrides = {}
        if args.model is not None:
            overrides["stt_model"] = args.model
        if args.model_dir is not None:
            overrides["translation_model_dir"] = args.model_dir
        if args.threads is not None:
            overrides["translation_cpu_threads"] = args.threads
        if args.no_glossary:
            overrides["translation_use_glossary"] = False
        if not args.realtime:
            # File mode feeds audio faster than the models run; do not drop anything.
            overrides.update(speech_queue_size=10_000, text_queue_size=10_000)
        config = replace(config, **overrides)
        validate_config(config)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2

    # Windows consoles/pipes may use cp949: replace unprintable characters instead of crashing.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if not Path(args.wav).is_file():  # checked before the slow model loading
        print(f"error: audio file not found: {args.wav}", file=sys.stderr)
        return 1
    setup_logging(config.log_dir, config.log_level)

    recognizer, translator = Recognizer(config), Translator(config)
    try:
        start = time.perf_counter()
        recognizer.load_model()
        translator.load_model()
        load_seconds = time.perf_counter() - start
        chunks = iter_wav_chunks(args.wav, config.chunk_ms, realtime=args.realtime)
        result = translate_stream(chunks, config, recognizer, translator,
                                  on_segment=_print_segment)
    except (AudioError, SttError, TranslationError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    _print_summary(result, load_seconds)
    if result.timed_out:
        print("error: processing timed out; results are incomplete", file=sys.stderr)
        return 1
    if result.stats.utterances == 0:
        print("error: no speech detected in the audio", file=sys.stderr)
        return 1
    if result.count(OK) + result.count(EMPTY) < result.stats.utterances:
        print("error: some utterances failed or were dropped", file=sys.stderr)
        return 1
    if result.count(OK) == 0:
        print("error: no words recognized in the audio", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
