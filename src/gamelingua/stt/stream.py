"""Connect VAD -> speech_queue -> STT worker. (Capture and translation are not included yet.)

    audio chunks -> StreamingSegmenter -> speech_queue (BoundedQueue) -> Worker(STT) -> results
"""
import logging
import threading
import time
from dataclasses import dataclass, field

from gamelingua.audio.vad import StreamingSegmenter, VadStats
from gamelingua.config import Config
from gamelingua.pipeline import Pipeline
from gamelingua.utils.queue_utils import BoundedQueue

logger = logging.getLogger(__name__)


@dataclass
class StreamResult:
    items: list = field(default_factory=list)  # [(Utterance, TranscriptionResult), ...] in time order
    stats: VadStats = None
    stt_failed: int = 0                        # utterances where STT raised an error
    timed_out: bool = False                    # STT did not finish within the wait limit


def transcribe_stream(chunks, config: Config, recognizer, classifier=None,
                      wait_seconds: float = 120.0) -> StreamResult:
    """Run an iterable of 16kHz mono chunks through VAD and STT. Blocks until finished.

    The recognizer (and its model) is passed in, so the model is created only once.
    """
    speech_q = BoundedQueue("speech_queue", config.speech_queue_size)
    result = StreamResult()
    lock = threading.Lock()
    done = 0

    def stt_step(utterance):
        nonlocal done
        try:
            res = recognizer.transcribe_audio(utterance.audio, label=f"utt@{utterance.start_time:.1f}s")
            with lock:
                result.items.append((utterance, res))
        except Exception:
            with lock:
                result.stt_failed += 1
            logger.exception("STT failed for one utterance; skipping it")
        finally:
            with lock:
                done += 1

    pipeline = Pipeline(join_timeout=config.join_timeout_seconds)
    pipeline.add_queue(speech_q)
    pipeline.add_worker("stt", stt_step, speech_q)
    segmenter = StreamingSegmenter(config, classifier=classifier, out_queue=speech_q)
    pipeline.start()
    try:
        for chunk in chunks:
            segmenter.process(chunk)
        segmenter.flush()
        # Items dropped from the full queue never reach the worker, so do not wait for them.
        expected = segmenter.stats.utterances - speech_q.dropped_count
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            with lock:
                if done >= expected:
                    break
            time.sleep(0.02)
        else:
            result.timed_out = True
            logger.warning("STT did not finish within %.0fs", wait_seconds)
    finally:
        pipeline.stop()
    result.items.sort(key=lambda pair: pair[0].start_time)
    result.stats = segmenter.stats
    return result
