"""Live translation: WASAPI loopback capture -> VAD -> STT worker -> translation worker.

    PortAudio thread : callback -> audio queue                    (audio/capture.py)
    caller thread    : audio queue -> 16kHz chunks -> VAD -> speech_queue
    worker threads   : STT -> text_queue -> translation -> on_segment  (integration/stream.py)

Models are loaded before the capture starts. Audio and text stay in memory only.
"""
import logging
import time
from bisect import bisect_left
from dataclasses import dataclass

import numpy as np

from gamelingua.audio.capture import CaptureError, CaptureStats, LoopbackCapture
from gamelingua.audio.preprocess import STT_SAMPLE_RATE
from gamelingua.audio.vad import SileroClassifier
from gamelingua.config import Config
from gamelingua.integration.stream import RunResult, translate_stream

logger = logging.getLogger(__name__)

LOOKBACK_CHUNKS = 16       # about 0.5s of chunks, used to estimate when speech ended
LIVE_WAIT_SECONDS = 30.0   # longest wait for pending utterances after the capture stopped


class SilenceGate:
    """Do not run the VAD model on digital silence (the zeros filled in while nothing plays).

    The first `lead_blocks` silent blocks still go to the model, so that its re-fed history
    is all zeros before we start skipping. Quiet but non-zero audio is always classified.
    """

    def __init__(self, classifier, lead_blocks: int = 2):
        self.classifier = classifier
        self.lead_blocks = lead_blocks
        self.skipped_blocks = 0
        self.classified_blocks = 0
        self._silent_run = 0

    def speech_probs(self, audio) -> np.ndarray:
        self._silent_run = 0 if np.any(audio) else self._silent_run + 1
        if self._silent_run > self.lead_blocks:
            self.skipped_blocks += 1
            return np.zeros(len(audio) // 512, dtype=np.float32)
        self.classified_blocks += 1
        return self.classifier.speech_probs(audio)


class ArrivalClock:
    """Remember when each part of the stream arrived: stream position -> wall-clock time.

    Needed to measure latency from the END OF SPEECH, which VAD only reports later.
    """

    def __init__(self, keep_seconds: float, clock=time.perf_counter):
        self.clock = clock
        self.keep_samples = int(keep_seconds * STT_SAMPLE_RATE)
        self._ends, self._times = [], []   # samples received so far, and when
        self.samples = 0

    def add(self, n_samples: int) -> None:
        self.samples += n_samples
        self._ends.append(self.samples)
        self._times.append(self.clock())
        old = bisect_left(self._ends, self.samples - self.keep_samples)
        if old > 1000:                     # trim in batches, so memory stays bounded
            del self._ends[:old], self._times[:old]

    def time_of(self, stream_seconds: float) -> float:
        if not self._ends:
            return self.clock()
        target = int(round(stream_seconds * STT_SAMPLE_RATE))
        i = min(bisect_left(self._ends, target), len(self._ends) - 1)
        # The last samples before a pause stay buffered until more data (or filled silence)
        # arrives, i.e. late. Audio plays in real time, so also count forward from the chunks
        # just before, and take the earliest answer.
        return min([self._times[i]] + [
            self._times[k] + (target - self._ends[k]) / STT_SAMPLE_RATE
            for k in range(max(0, i - LOOKBACK_CHUNKS), i)])


@dataclass
class LiveResult:
    run: RunResult
    capture: CaptureStats
    capture_error: str = ""        # empty = the capture ended normally
    audio_seconds: float = 0.0     # audio delivered to the VAD
    vad_classified: int = 0        # VAD blocks sent to the model
    vad_skipped: int = 0           # digital-silence blocks that skipped the model


def run_live(config: Config, recognizer, translator, device=None, duration=None,
             stop_event=None, abort_event=None, classifier=None, on_segment=None,
             on_capture_start=None, on_capture_stop=None, capture_factory=LoopbackCapture,
             wait_seconds: float = LIVE_WAIT_SECONDS) -> LiveResult:
    """Translate the system audio until `duration` passes or `stop_event` is set.

    A capture error ends the stream but does not raise: utterances already captured are still
    translated, and the error is returned in `capture_error`.
    """
    capture = capture_factory(config, device)
    gate = SilenceGate(classifier or SileroClassifier(config.vad_warmup_frames))
    arrivals = ArrivalClock(keep_seconds=config.max_speech_seconds + 30)
    errors = []

    def chunks():
        # translate_stream loads the models before it asks for the first chunk,
        # so the device is opened only when everything is ready.
        if stop_event is not None and stop_event.is_set():
            return
        try:
            with capture:   # closes the device before we wait for the pending utterances
                if on_capture_start is not None:
                    on_capture_start(capture.device)
                for chunk in capture.chunks(duration, stop_event):
                    arrivals.add(len(chunk))
                    yield chunk
        except (CaptureError, OSError) as e:
            errors.append(str(e))
            logger.error("capture failed: %s", e)
        if on_capture_stop is not None:
            on_capture_stop()

    run = translate_stream(chunks(), config, recognizer, translator, classifier=gate,
                           on_segment=on_segment, wait_seconds=wait_seconds,
                           speech_end_clock=arrivals.time_of, abort_event=abort_event)
    return LiveResult(run=run, capture=capture.stats, capture_error=errors[0] if errors else "",
                      audio_seconds=arrivals.samples / STT_SAMPLE_RATE,
                      vad_classified=gate.classified_blocks, vad_skipped=gate.skipped_blocks)
