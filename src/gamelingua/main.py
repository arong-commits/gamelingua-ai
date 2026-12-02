"""Entry point: python -m gamelingua.main [config.json]. (STT/translation/overlay: not yet implemented)"""
import logging
import signal
import sys

from gamelingua.config import load_config
from gamelingua.pipeline import Pipeline
from gamelingua.utils.logger import setup_logging
from gamelingua.utils.queue_utils import BoundedQueue

logger = logging.getLogger(__name__)


def build_pipeline(config) -> Pipeline:
    pipeline = Pipeline(join_timeout=config.join_timeout_seconds)
    pipeline.add_queue(BoundedQueue("audio_queue", config.audio_queue_size))
    pipeline.add_queue(BoundedQueue("speech_queue", config.speech_queue_size))
    pipeline.add_queue(BoundedQueue("text_queue", config.text_queue_size))
    return pipeline


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        config = load_config(argv[0] if argv else None)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)  # logging is not set up yet
        return 2
    setup_logging(config.log_dir, config.log_level)
    pipeline = build_pipeline(config)

    # Ctrl+C / termination -> ask all threads to stop
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: pipeline.stop_event.set())

    try:
        pipeline.start()
        logger.info("started (press Ctrl+C to quit)")
        while not pipeline.stop_event.wait(timeout=0.5):
            pass
    except Exception:
        logger.exception("unexpected error")
        return 1
    finally:
        pipeline.stop()
        logger.info("shutdown complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
