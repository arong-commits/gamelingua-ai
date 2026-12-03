"""Try VAD (and optionally STT) on a WAV file by simulating a live audio stream.

Usage: python -m gamelingua.audio.cli sample.wav [--transcribe] [--realtime] [--config c.json]
"""
import argparse
import sys
from dataclasses import replace

from gamelingua.audio.preprocess import AudioError, iter_wav_chunks
from gamelingua.audio.vad import StreamingSegmenter
from gamelingua.config import load_config
from gamelingua.stt.recognizer import Recognizer
from gamelingua.stt.stream import transcribe_stream
from gamelingua.utils.logger import setup_logging


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="VAD (+ STT) on a WAV file, as a simulated stream")
    parser.add_argument("wav", help="path to a WAV file")
    parser.add_argument("--config", help="path to a JSON config file")
    parser.add_argument("--transcribe", action="store_true", help="also run speech recognition")
    parser.add_argument("--realtime", action="store_true",
                        help="feed audio at real-time speed (queue limits apply as in a live run)")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    if not args.realtime:
        # Offline file mode feeds audio faster than STT runs; avoid dropping utterances.
        config = replace(config, speech_queue_size=10_000)
    setup_logging(config.log_dir, config.log_level)

    try:
        chunks = iter_wav_chunks(args.wav, config.chunk_ms, realtime=args.realtime)
        if args.transcribe:
            result = transcribe_stream(chunks, config, Recognizer(config))
            for utt, res in result.items:
                print(f"[{utt.start_time:6.2f}s - {utt.end_time:6.2f}s] {res.text}")
            if result.stt_failed or result.timed_out:
                print(f"warning: stt_failed={result.stt_failed}, timed_out={result.timed_out}",
                      file=sys.stderr)
        else:
            segmenter = StreamingSegmenter(config)
            utterances = []
            for chunk in chunks:
                utterances += segmenter.process(chunk)
            utterances += segmenter.flush()
            for utt in utterances:
                note = " (forced split)" if utt.forced_split else ""
                print(f"[{utt.start_time:6.2f}s - {utt.end_time:6.2f}s] {utt.duration:.2f}s{note}")
    except AudioError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
