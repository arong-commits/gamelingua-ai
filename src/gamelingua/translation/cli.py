"""CLI to translate English to Korean with the local model.

Usage: python -m gamelingua.translation.cli "Spike down."    # one sentence
       python -m gamelingua.translation.cli                  # type sentences (empty line to quit)
"""
import argparse
import sys
from dataclasses import replace

from gamelingua.config import load_config, validate_config
from gamelingua.translation.errors import InvalidInputError, TranslationError
from gamelingua.translation.translator import Translator
from gamelingua.utils.logger import setup_logging


def _print_translation(translator: Translator, text: str) -> None:
    result = translator.translate(text)
    print(result.text, flush=True)
    print(f"[{result.elapsed_seconds:.2f}s inference]", file=sys.stderr)


def _interactive(translator: Translator) -> int:
    translator.load_model()  # load before the first input, not during it
    print("Type an English sentence (empty line to quit).", file=sys.stderr)
    while True:
        try:
            line = input("> ")
        except (EOFError, KeyboardInterrupt):
            return 0
        if not line.strip():
            return 0
        try:
            _print_translation(translator, line)
        except InvalidInputError as e:
            print(f"error: {e}", file=sys.stderr)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="English -> Korean translation (local model)")
    parser.add_argument("text", nargs="?", help="English sentence; omit for interactive mode")
    parser.add_argument("--config", help="path to a JSON config file")
    parser.add_argument("--model-dir", help="override the model folder")
    parser.add_argument("--threads", type=int, help="number of CPU threads")
    parser.add_argument("--no-glossary", action="store_true", help="disable Valorant term rewriting")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        overrides = {}
        if args.model_dir is not None:
            overrides["translation_model_dir"] = args.model_dir
        if args.threads is not None:
            overrides["translation_cpu_threads"] = args.threads
        if args.no_glossary:
            overrides["translation_use_glossary"] = False
        config = replace(config, **overrides)
        validate_config(config)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2

    # Windows consoles/pipes may use cp949: replace unprintable characters instead of crashing.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    setup_logging(config.log_dir, config.log_level)
    translator = Translator(config)
    try:
        if args.text is None:
            return _interactive(translator)
        _print_translation(translator, args.text)
    except TranslationError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
