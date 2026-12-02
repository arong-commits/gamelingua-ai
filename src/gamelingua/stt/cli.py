"""CLI to try speech recognition on a WAV file.

Usage: python -m gamelingua.stt.cli sample.wav [--config config.json] [--model small.en]
"""
import argparse
import sys

from gamelingua.config import load_config
from gamelingua.stt.recognizer import Recognizer, SttError
from gamelingua.utils.logger import setup_logging


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="English speech recognition (faster-whisper)")
    parser.add_argument("wav", help="path to an audio file (WAV)")
    parser.add_argument("--config", help="path to a JSON config file")
    parser.add_argument("--model", help="override the model name (e.g. small.en)")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        if args.model:
            from dataclasses import replace
            config = replace(config, stt_model=args.model)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2

    setup_logging(config.log_dir, config.log_level)
    try:
        result = Recognizer(config).transcribe_file(args.wav)
    except SttError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(result.text)
    print(f"[{result.audio_seconds:.1f}s audio, {result.elapsed_seconds:.2f}s inference]",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
