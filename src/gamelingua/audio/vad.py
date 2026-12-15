"""Voice activity detection (VAD) -> utterances.

Silero VAD is reused from faster-whisper (bundled ONNX model, already a dependency), so no new
package is needed. `get_vad_model()` is cached by faster-whisper: the model is loaded only once.

Two layers (kept separate so the logic can be tested without any AI model):
  1. SileroClassifier  : audio frames -> speech probability per frame (needs the model)
  2. UtteranceDetector : probabilities -> utterances (pure Python state machine)
StreamingSegmenter connects them and can push utterances into a BoundedQueue.
"""
import logging
import math
import time
from collections import deque
from dataclasses import dataclass

import numpy as np

from gamelingua.audio.preprocess import STT_SAMPLE_RATE
from gamelingua.config import Config

logger = logging.getLogger(__name__)

FRAME_SAMPLES = 512                                   # Silero VAD frame size at 16kHz
FRAME_SECONDS = FRAME_SAMPLES / STT_SAMPLE_RATE       # 0.032s


@dataclass
class Utterance:
    audio: np.ndarray          # 16kHz mono float32
    start_time: float          # seconds from the start of the stream
    end_time: float
    forced_split: bool = False  # True if cut because it hit max_speech_seconds
    speech_end_time: float = None  # end of the last speech frame (end_time includes padding)
    release_stream_time: float = None  # stream position at the end of the VAD block that emitted it

    @property
    def duration(self) -> float:
        return self.end_time - self.start_time


@dataclass
class VadStats:
    """Counters for logging. `lost` items are speech data that never reached STT."""
    frames: int = 0
    utterances: int = 0
    forced_splits: int = 0
    discarded_short: int = 0   # too short to be speech (below vad_min_speech_ms)
    queue_dropped: int = 0     # dropped because the output queue was full
    vad_seconds: float = 0.0   # time spent in the VAD model

    def log_summary(self) -> None:
        audio_seconds = self.frames * FRAME_SECONDS
        rtf = self.vad_seconds / audio_seconds if audio_seconds else 0.0
        logger.info(
            "VAD summary: audio=%.1fs, vad_time=%.3fs (real-time factor %.3f), utterances=%d, "
            "forced_splits=%d, discarded_short=%d, queue_dropped=%d",
            audio_seconds, self.vad_seconds, rtf, self.utterances, self.forced_splits,
            self.discarded_short, self.queue_dropped)


class SileroClassifier:
    """Speech probability for each 512-sample frame, using faster-whisper's Silero model."""

    def __init__(self, warmup_frames: int = 8):
        from faster_whisper.vad import get_vad_model  # imported here: tests need no model

        self._model = get_vad_model()
        self._history = np.zeros(0, dtype=np.float32)
        self._warmup_samples = warmup_frames * FRAME_SAMPLES

    def speech_probs(self, audio) -> np.ndarray:
        """`audio`: float32 mono 16kHz, length must be a multiple of 512."""
        audio = np.asarray(audio, dtype=np.float32)
        if len(audio) == 0:
            return np.zeros(0, dtype=np.float32)
        # The model call has no memory between calls, so re-feed some past audio as context.
        x = np.concatenate([self._history, audio])
        skip = len(self._history) // FRAME_SAMPLES
        probs = np.asarray(self._model(x)).reshape(-1)[skip:]
        self._history = x[-self._warmup_samples:] if self._warmup_samples else x[:0]
        return probs


class UtteranceDetector:
    """State machine: one (frame, speech probability) at a time -> finished utterances."""

    def __init__(self, config: Config, stats: VadStats = None):
        ms = FRAME_SECONDS * 1000
        self.stats = stats or VadStats()
        self.threshold = config.vad_threshold
        self.neg_threshold = max(config.vad_threshold - 0.15, 0.01)  # hysteresis
        self.min_silence_frames = max(1, math.ceil(config.vad_min_silence_ms / ms))
        self.min_speech_frames = max(1, math.ceil(config.vad_min_speech_ms / ms))
        self.pad_frames = math.ceil(config.vad_pad_ms / ms)
        self.max_frames = max(1, int(config.max_speech_seconds / FRAME_SECONDS))
        self._preroll = deque(maxlen=self.pad_frames)  # recent silence, to keep the word start
        self._index = 0                                # frames seen so far
        self._reset()

    def _reset(self):
        self._in_speech = False
        self._frames = []
        self._start_index = 0
        self._speech_frames = 0
        self._silence_run = 0
        self._continued = False   # True after a forced split: the rest is not a "short click"

    def feed(self, frame, prob: float) -> list:
        """Process one frame. Return the utterances finished by this frame (usually none)."""
        index = self._index
        self._index += 1
        self.stats.frames += 1
        finished = []
        if not self._in_speech:
            if prob >= self.threshold:
                preroll = list(self._preroll)
                self._preroll.clear()
                self._in_speech = True
                self._frames = preroll + [frame]
                self._start_index = index - len(preroll)
                self._speech_frames, self._silence_run = 1, 0
            else:
                self._preroll.append(frame)
            return finished

        self._frames.append(frame)
        if prob < self.neg_threshold:
            self._silence_run += 1
        else:
            self._silence_run = 0
            self._speech_frames += 1

        if self._silence_run >= self.min_silence_frames:
            self._finish(finished)
        elif len(self._frames) >= self.max_frames:
            if self._speech_frames == 0:
                # A whole window after a split had no speech: the speaker stopped. Do not send
                # silence to STT; go back to waiting (the last frames stay as pre-roll).
                self._preroll.extend(self._frames)
                self._reset()
                return finished
            # Too long: cut here and keep listening (the speaker is still talking).
            self._emit(finished, trim=0, forced=True)
            self._frames, self._speech_frames, self._silence_run = [], 0, 0
            self._start_index = index + 1
            self._continued = True
        return finished

    def flush(self) -> list:
        """End of stream: finish an utterance that is still in progress."""
        finished = []
        if self._in_speech:
            self._finish(finished)
        return finished

    def _finish(self, finished: list) -> None:
        """Speech ended. Trim long trailing silence, drop too-short sounds."""
        extra_silence = max(0, self._silence_run - self.pad_frames)
        if self._continued:
            # Rest of a long utterance: keep it even if short, but skip if it is only silence.
            if self._speech_frames > 0:
                self._emit(finished, trim=extra_silence, forced=False)
        elif self._speech_frames >= self.min_speech_frames:
            self._emit(finished, trim=extra_silence, forced=False)
        else:
            self.stats.discarded_short += 1
        self._preroll.clear()
        self._reset()

    def _emit(self, finished: list, trim: int, forced: bool) -> None:
        frames = self._frames[:len(self._frames) - trim] if trim else self._frames
        start = self._start_index * FRAME_SECONDS
        finished.append(Utterance(
            audio=np.concatenate(frames).astype(np.float32),
            start_time=start,
            end_time=start + len(frames) * FRAME_SECONDS,
            forced_split=forced,
            speech_end_time=start + (len(self._frames) - self._silence_run) * FRAME_SECONDS))
        self.stats.utterances += 1
        if forced:
            self.stats.forced_splits += 1


class StreamingSegmenter:
    """Feed audio chunks of any size; get utterances. Optionally push them to a BoundedQueue."""

    def __init__(self, config: Config, classifier=None, out_queue=None):
        self.stats = VadStats()
        self.classifier = classifier or SileroClassifier(config.vad_warmup_frames)
        self.detector = UtteranceDetector(config, self.stats)
        self.out_queue = out_queue
        self._block = config.vad_block_frames
        self._samples = np.zeros(0, dtype=np.float32)  # audio not yet cut into frames
        self._frames = []                              # full frames waiting for a VAD block

    def process(self, chunk) -> list:
        """Add a 16kHz mono float32 chunk. Return utterances finished by it."""
        self._samples = np.concatenate([self._samples, np.asarray(chunk, dtype=np.float32)])
        n_frames = len(self._samples) // FRAME_SAMPLES
        for i in range(n_frames):
            self._frames.append(self._samples[i * FRAME_SAMPLES:(i + 1) * FRAME_SAMPLES])
        self._samples = self._samples[n_frames * FRAME_SAMPLES:]
        finished = []
        while len(self._frames) >= self._block:
            finished += self._classify_block(self._block)
        return finished

    def flush(self) -> list:
        """End of stream: process leftover audio (zero-padded) and finish the last utterance."""
        if len(self._samples):
            pad = FRAME_SAMPLES - len(self._samples)
            self._frames.append(np.pad(self._samples, (0, pad)))
            self._samples = np.zeros(0, dtype=np.float32)
        finished = self._classify_block(len(self._frames)) if self._frames else []
        finished += self._emit_all(self.detector.flush())
        self.stats.log_summary()
        return finished

    def _classify_block(self, n: int) -> list:
        frames, self._frames = self._frames[:n], self._frames[n:]
        start = time.perf_counter()
        probs = self.classifier.speech_probs(np.concatenate(frames))
        self.stats.vad_seconds += time.perf_counter() - start
        finished = []
        for frame, prob in zip(frames, probs):
            finished += self.detector.feed(frame, float(prob))
        return self._emit_all(finished)

    def _emit_all(self, utterances: list) -> list:
        release_time = self.stats.frames * FRAME_SECONDS  # frames classified so far (incl. flush padding)
        for utt in utterances:
            utt.release_stream_time = release_time
        if self.out_queue is not None:
            for utt in utterances:
                if self.out_queue.put(utt):  # True = the oldest item was dropped (data loss)
                    self.stats.queue_dropped += 1
        return utterances
