"""Connect VAD -> STT worker -> translation worker.

    audio chunks -> StreamingSegmenter -> speech_queue -> Worker(STT)
                 -> text_queue -> Worker(translation) -> results

STT and translation run in separate threads, so a slow translation does not stop recognition.
Spoken text is never written to the log (privacy); only statuses and timings are.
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

OK = "ok"
EMPTY = "empty"                            # STT found no words
STT_FAILED = "stt_failed"
TRANSLATION_FAILED = "translation_failed"  # the English text is still available


@dataclass
class SegmentResult:
    """Outcome of one utterance."""
    start_time: float
    end_time: float
    status: str = OK
    source_text: str = ""
    translated_text: str = ""
    error: str = ""                   # exception class name only (messages may contain speech)
    stt_seconds: float = 0.0
    translation_seconds: float = 0.0
    total_seconds: float = 0.0        # VAD emitted the utterance -> done (includes queue waiting)
    speech_wait_seconds: float = 0.0  # waiting in speech_queue
    text_wait_seconds: float = 0.0    # waiting in text_queue
    vad_wait_seconds: float = None    # speech ended -> VAD emitted it (live input only)
    # Measurement metadata (time.perf_counter() values for emitted_at / ready_at)
    forced_split: bool = False
    speech_end_time: float = None
    release_stream_time: float = None
    emitted_at: float = None          # put into speech_queue
    ready_at: float = None            # result done; total_seconds = ready_at - emitted_at

    @property
    def latency_seconds(self):
        """Speech ended -> result ready, or None if the end of speech has no wall-clock time."""
        return None if self.vad_wait_seconds is None else self.vad_wait_seconds + self.total_seconds


@dataclass
class RunResult:
    segments: list = field(default_factory=list)  # SegmentResult, in time order
    stats: VadStats = None
    speech_dropped: int = 0           # lost before STT (speech queue full)
    text_dropped: int = 0             # lost before translation (text queue full)
    elapsed_seconds: float = 0.0      # whole stream, model loading not included
    timed_out: bool = False
    aborted: bool = False             # the caller gave up waiting for pending utterances
    speech_peak: int = 0              # largest speech queue backlog
    text_peak: int = 0                # largest text queue backlog
    releases: list = None             # metadata of every VAD release (only with keep_release_log)

    @property
    def unfinished(self) -> int:
        """Utterances with no result that were not dropped by a queue either."""
        if self.stats is None:
            return 0
        return max(0, self.stats.utterances - len(self.segments)
                   - self.speech_dropped - self.text_dropped)

    def count(self, status: str) -> int:
        return sum(1 for s in self.segments if s.status == status)


class _TimestampingQueue:
    """Lets the segmenter push into a BoundedQueue while remembering when each utterance arrived."""

    def __init__(self, target: BoundedQueue, speech_end_clock=None, release_log=None):
        self.target = target
        self.speech_end_clock = speech_end_clock
        self.release_log = release_log   # list or None; metadata only, no audio or text

    def put(self, utterance) -> bool:
        now = time.perf_counter()
        if self.release_log is not None:
            self.release_log.append({
                "start_time": utterance.start_time, "end_time": utterance.end_time,
                "speech_end_time": utterance.speech_end_time,
                "release_stream_time": utterance.release_stream_time,
                "forced_split": utterance.forced_split, "emitted_at": now})
        vad_wait = None
        if self.speech_end_clock is not None:
            vad_wait = max(0.0, now - self.speech_end_clock(utterance.speech_end_time))
        return self.target.put((utterance, now, vad_wait))


def translate_stream(chunks, config: Config, recognizer, translator, classifier=None,
                     on_segment=None, wait_seconds: float = 120.0, speech_end_clock=None,
                     abort_event=None, keep_release_log: bool = False) -> RunResult:
    """Run 16kHz mono chunks through VAD, STT and translation. Blocks until finished.

    `recognizer` and `translator` are passed in, so each model is loaded only once and can be
    reused for further calls. `on_segment(SegmentResult)` is called from a worker thread as
    soon as an utterance is done. `speech_end_clock(stream_seconds)` returns the
    time.perf_counter() value at which that moment of audio arrived (live input).
    Setting `abort_event` stops waiting for utterances that are still pending.
    `keep_release_log=True` fills `RunResult.releases` (timing metadata of every release).
    """
    # Load before the stream starts: loading takes seconds and the queues would overflow.
    # A load failure is raised here, once, instead of once per utterance.
    recognizer.load_model()
    translator.load_model()

    speech_q = BoundedQueue("speech_queue", config.speech_queue_size)
    text_q = BoundedQueue("text_queue", config.text_queue_size)
    result = RunResult()
    segments = []
    lock = threading.Lock()

    def finish(segment, emitted_at):
        segment.ready_at = time.perf_counter()
        segment.total_seconds = segment.ready_at - emitted_at
        logger.info("segment %.2f-%.2fs: status=%s, stt=%.2fs, translation=%.2fs, total=%.2fs",
                    segment.start_time, segment.end_time, segment.status, segment.stt_seconds,
                    segment.translation_seconds, segment.total_seconds)
        try:
            if on_segment is not None:
                on_segment(segment)
        finally:
            with lock:
                segments.append(segment)  # counted as done only after the callback ran

    def fail(segment, status, error):
        segment.status = status
        segment.error = type(error).__name__
        # No traceback or message here: they could contain the spoken text.
        logger.error("%s for segment at %.2fs (%s)", status, segment.start_time, segment.error)

    def stt_step(item):
        utterance, emitted_at, vad_wait = item
        start = time.perf_counter()
        segment = SegmentResult(utterance.start_time, utterance.end_time,
                                speech_wait_seconds=start - emitted_at, vad_wait_seconds=vad_wait,
                                forced_split=utterance.forced_split,
                                speech_end_time=utterance.speech_end_time,
                                release_stream_time=utterance.release_stream_time,
                                emitted_at=emitted_at)
        try:
            res = recognizer.transcribe_audio(utterance.audio,
                                              label=f"utt@{utterance.start_time:.1f}s")
            segment.stt_seconds = res.elapsed_seconds
            segment.source_text = res.text.strip()
        except Exception as e:
            segment.stt_seconds = time.perf_counter() - start
            fail(segment, STT_FAILED, e)
        else:
            if segment.source_text:
                return segment, emitted_at, time.perf_counter()  # goes to text_queue
            segment.status = EMPTY
        finish(segment, emitted_at)
        return None

    def translation_step(item):
        segment, emitted_at, queued_at = item
        start = time.perf_counter()
        segment.text_wait_seconds = start - queued_at
        try:
            res = translator.translate(segment.source_text)
            segment.translation_seconds = res.elapsed_seconds
            segment.translated_text = res.text.strip()
            if not segment.translated_text:
                segment.status = TRANSLATION_FAILED
                segment.error = "EmptyTranslation"
        except Exception as e:
            segment.translation_seconds = time.perf_counter() - start
            fail(segment, TRANSLATION_FAILED, e)
        finish(segment, emitted_at)

    pipeline = Pipeline(join_timeout=config.join_timeout_seconds)
    pipeline.add_queue(speech_q)
    pipeline.add_queue(text_q)
    pipeline.add_worker("stt", stt_step, speech_q, text_q)
    pipeline.add_worker("translation", translation_step, text_q)
    release_log = [] if keep_release_log else None
    segmenter = StreamingSegmenter(config, classifier=classifier,
                                   out_queue=_TimestampingQueue(speech_q, speech_end_clock, release_log))
    started = time.perf_counter()
    pipeline.start()
    try:
        for chunk in chunks:
            segmenter.process(chunk)
        segmenter.flush()
        deadline = time.monotonic() + wait_seconds
        while True:
            with lock:
                done = len(segments)
            # Dropped items never finish, so they count as accounted for.
            if done + speech_q.dropped_count + text_q.dropped_count >= segmenter.stats.utterances:
                break
            if abort_event is not None and abort_event.is_set():
                result.aborted = True
                break
            if time.monotonic() >= deadline:
                result.timed_out = True
                logger.warning("processing did not finish within %.0fs", wait_seconds)
                break
            time.sleep(0.02)
        result.elapsed_seconds = time.perf_counter() - started
    finally:
        pipeline.stop()
    with lock:
        result.segments = sorted(segments, key=lambda s: s.start_time)
    result.stats = segmenter.stats
    result.releases = release_log
    result.speech_dropped = speech_q.dropped_count
    result.text_dropped = text_q.dropped_count
    result.speech_peak = speech_q.peak_size
    result.text_peak = text_q.peak_size
    return result
