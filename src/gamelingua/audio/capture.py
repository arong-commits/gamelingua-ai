"""Capture system output audio with WASAPI loopback (Windows, PyAudioWPatch).

    PortAudio thread: callback -> BoundedQueue (only copies the block, no processing)
    Caller thread:    queue -> fill silence -> mono -> resample -> 16kHz chunks

WASAPI loopback may deliver NO data while nothing is playing, so silence is filled here
based on a monotonic clock. Missing data is not an error; a stream that became inactive is.
Nothing is written to disk by this module.
"""
import logging
import math
import queue
import time
from dataclasses import dataclass

import numpy as np

from gamelingua.audio.preprocess import STT_SAMPLE_RATE, AudioError, resample, to_mono
from gamelingua.config import Config
from gamelingua.utils.queue_utils import BoundedQueue

logger = logging.getLogger(__name__)

POLL_SECONDS = 0.05        # how long one queue wait lasts (also the stop / Ctrl+C reaction time)
IDLE_SECONDS = 0.2         # no block for this long -> treat as silence
HOLDBACK_SECONDS = 0.1     # never fill the newest part: a real block may still arrive for it
MAX_FILL_SECONDS = 2.0     # one fill never creates more zeros than this (bounded memory)
HEALTH_SECONDS = 0.5       # how often the stream is checked for a device error
RESAMPLE_CONTEXT = 64      # input samples of context on each side (> half of the 101-tap filter)


class CaptureError(AudioError):
    """The audio device cannot be listed, opened or kept running."""


@dataclass(frozen=True)
class LoopbackDevice:
    index: int
    name: str
    channels: int
    sample_rate: int
    is_default: bool = False


@dataclass
class CaptureStats:
    blocks_received: int = 0      # real blocks delivered by the callback
    blocks_dropped: int = 0       # blocks lost because the queue was full
    lost_seconds: float = 0.0     # audio inside those blocks
    input_overflows: int = 0      # overflow reported by the driver (amount unknown)
    silence_seconds: float = 0.0  # zeros added while no data arrived
    overlap_seconds: float = 0.0  # late audio that covers time already filled with zeros
    skipped_seconds: float = 0.0  # time not filled because of MAX_FILL_SECONDS
    chunks_out: int = 0
    queue_peak: int = 0           # largest audio queue backlog (blocks)


def _load_pyaudio():
    try:
        import pyaudiowpatch
    except (ImportError, OSError) as e:  # OSError: the DLL is blocked or broken
        raise CaptureError(f"PyAudioWPatch is not available (Windows only): {e}") from e
    return pyaudiowpatch


def _to_device(info, default_index) -> LoopbackDevice:
    return LoopbackDevice(index=int(info["index"]), name=info["name"],
                          channels=int(info["maxInputChannels"]),
                          sample_rate=int(info["defaultSampleRate"]),
                          is_default=info["index"] == default_index)


def _query_devices(pa) -> list:
    try:
        try:
            default_index = pa.get_default_wasapi_loopback()["index"]
        except LookupError:
            default_index = None
        return [_to_device(d, default_index) for d in pa.get_loopback_device_info_generator()]
    except (OSError, LookupError) as e:
        raise CaptureError(f"cannot list WASAPI loopback devices: {e}") from e


def list_loopback_devices(pyaudio_module=None) -> list:
    """Return the loopback devices (one per active output device)."""
    pyaudio = pyaudio_module or _load_pyaudio()
    pa = pyaudio.PyAudio()
    try:
        return _query_devices(pa)
    finally:
        pa.terminate()


def select_device(devices, spec=None) -> LoopbackDevice:
    """spec: None = default output, a number = device index, otherwise part of the name."""
    if not devices:
        raise CaptureError("no WASAPI loopback device found")
    if spec is None or str(spec).strip() == "":
        matches = [d for d in devices if d.is_default]
        if not matches:
            raise CaptureError("no default output device; choose one with --device")
        return matches[0]
    text = str(spec).strip()
    if text.isdigit():
        matches = [d for d in devices if d.index == int(text)]
    else:
        matches = [d for d in devices if text.lower() in d.name.lower()]
    if not matches:
        raise CaptureError(f"output device not found: {text!r}")
    if len(matches) > 1:
        raise CaptureError(f"{len(matches)} devices match {text!r}; use the index")
    return matches[0]


class StreamResampler:
    """Resample chunk by chunk with the same result as converting the whole signal at once.

    Each call to the existing `resample()` gets extra samples on both sides (context), and the
    block length is a multiple of the rate ratio, so no fraction of a sample is ever rounded
    away. The right-hand context delays the output by a few milliseconds.
    """

    def __init__(self, src_rate: int, dst_rate: int = STT_SAMPLE_RATE):
        self.src_rate, self.dst_rate = src_rate, dst_rate
        g = math.gcd(src_rate, dst_rate)
        self._in_unit, self._out_unit = src_rate // g, dst_rate // g  # e.g. 441 -> 160
        self._context = math.ceil(RESAMPLE_CONTEXT / self._in_unit) * self._in_unit
        self._buffer = np.zeros(self._context, dtype=np.float32)  # starts with the left context
        self._total_in = 0
        self._total_out = 0

    def process(self, samples) -> np.ndarray:
        if self.src_rate == self.dst_rate:
            return np.asarray(samples, dtype=np.float32)
        self._total_in += len(samples)
        self._buffer = np.concatenate([self._buffer, np.asarray(samples, dtype=np.float32)])
        return self._convert()

    def flush(self) -> np.ndarray:
        """Return the delayed tail. Call once, at the end of the stream."""
        if self.src_rate == self.dst_rate:
            return np.zeros(0, dtype=np.float32)
        wanted = int(round(self._total_in * self.dst_rate / self.src_rate)) - self._total_out
        # Same edge as a whole conversion: the downsampling filter sees zeros after the end,
        # while upsampling (no filter) holds the last sample.
        edge = self._buffer[-1] if self.dst_rate > self.src_rate else 0.0
        pad = np.full(self._context + self._in_unit, edge, dtype=np.float32)
        self._buffer = np.concatenate([self._buffer, pad])
        return self._convert()[:max(0, wanted)]

    def _convert(self) -> np.ndarray:
        context = self._context
        usable = (len(self._buffer) - 2 * context) // self._in_unit * self._in_unit
        if usable <= 0:
            return np.zeros(0, dtype=np.float32)
        out = resample(self._buffer[:usable + 2 * context], self.src_rate, self.dst_rate)
        start = context // self._in_unit * self._out_unit
        out = out[start:start + usable // self._in_unit * self._out_unit]
        self._buffer = self._buffer[usable:]
        self._total_out += len(out)
        return out


class _CallbackQueue(BoundedQueue):
    """BoundedQueue without logging on drop: put() runs inside the audio callback."""

    def _log_drop(self) -> None:
        pass


class LoopbackCapture:
    """Use as a context manager, and iterate `chunks()` from the SAME thread
    (PyAudio objects must be created and closed in one thread).

        with LoopbackCapture(config) as capture:
            for chunk in capture.chunks(duration=10):   # 16kHz mono float32
                ...
    """

    def __init__(self, config: Config, device=None, pyaudio_module=None, clock=time.monotonic):
        self.config = config
        self.device_spec = device
        self.device = None
        self.stats = CaptureStats()
        self.is_silent = False       # True while no data arrives (this is not an error)
        self._pyaudio = pyaudio_module
        self._clock = clock
        self._pa = None
        self._stream = None
        self._queue = _CallbackQueue("audio_queue", config.audio_queue_size)
        self._position = 0           # source frames delivered so far (written by the callback)
        self._overflows = 0

    # ----- stream control -----
    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def start(self) -> None:
        pyaudio = self._pyaudio = self._pyaudio or _load_pyaudio()
        self._pa = pyaudio.PyAudio()
        try:
            self.device = select_device(_query_devices(self._pa), self.device_spec)
            rate = self.device.sample_rate
            self._resampler = StreamResampler(rate)
            self._pending = np.zeros(0, dtype=np.float32)
            self._expected_position = 0
            now = self._clock()
            self._covered_until = now    # output audio covers the time up to here
            self._last_arrival = now
            self._next_health = now + HEALTH_SECONDS
            self._stream = self._pa.open(
                format=pyaudio.paInt16, channels=self.device.channels, rate=rate,
                input=True, input_device_index=self.device.index,
                frames_per_buffer=max(1, rate * self.config.chunk_ms // 1000),
                stream_callback=self._callback)
        except CaptureError:
            self.close()
            raise
        except (OSError, ValueError) as e:
            self.close()
            raise CaptureError(f"cannot open the output device: {e}") from e
        logger.info("capture started: device=%d '%s', %d Hz, %d ch", self.device.index,
                    self.device.name, rate, self.device.channels)

    def close(self) -> None:
        """Safe to call more than once, also after a device error."""
        stream, pa = self._stream, self._pa
        self._stream = self._pa = None
        for step in ((stream.stop_stream, stream.close) if stream else ()):
            try:
                step()
            except OSError as e:
                logger.warning("error while closing the stream: %s", e)
        if pa:
            pa.terminate()
            self._queue.log_summary()

    def _callback(self, in_data, frame_count, time_info, status):
        # Runs on the PortAudio thread: keep it tiny.
        if status & self._pyaudio.paInputOverflow:
            self._overflows += 1
        self._queue.put((self._position, in_data, frame_count, self._clock()))
        self._position += frame_count
        return (None, self._pyaudio.paContinue)

    # ----- reading -----
    def chunks(self, duration=None, stop_event=None):
        """Yield 16kHz mono float32 chunks of config.chunk_ms until duration / stop_event.

        At the end the stream is stopped, queued audio is processed and the last
        (possibly shorter) chunk is yielded. Raise CaptureError if the device fails.
        """
        if self._stream is None:
            raise CaptureError("capture is not started")
        end = None if duration is None else self._clock() + duration
        while not (stop_event is not None and stop_event.is_set()):
            if end is not None and self._clock() >= end:
                break
            try:
                block = self._queue.get(timeout=POLL_SECONDS)
            except queue.Empty:
                block = None
            audio = self._fill_silence() if block is None else self._take(block)
            yield from self._emit(audio)
            self._check_health()
        self._stream.stop_stream()   # no more callbacks after this
        while self._queue.qsize():
            yield from self._emit(self._take(self._queue.get()))
        yield from self._emit(self._fill_silence(), final=True)

    def _take(self, block) -> np.ndarray:
        """Turn a queued block into source-rate mono audio, with any missing time as zeros."""
        position, data, frames, arrival = block
        rate = self.device.sample_rate
        parts = []
        lost = position - self._expected_position
        if lost > 0:    # dropped from the queue: keep the time axis with zeros
            self.stats.lost_seconds += lost / rate
            parts.append(self._zeros(lost, count_as_silence=False))
            self._covered_until += lost / rate
        self._expected_position = position + frames
        self.stats.blocks_received += 1

        gap = (arrival - frames / rate) - self._covered_until
        # While audio flows, small gaps are only timing jitter. After silence, close them exactly.
        if gap > (0 if self.is_silent else IDLE_SECONDS):
            parts.append(self._zeros(int(gap * rate)))
        elif gap < 0 and self.is_silent:
            self.stats.overlap_seconds += min(-gap, frames / rate)
        self.is_silent = False
        self._last_arrival = arrival
        self._covered_until = max(arrival, self._covered_until)

        samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
        if self.device.channels > 1:
            samples = to_mono(samples.reshape(-1, self.device.channels))
        parts.append(samples)
        return np.concatenate(parts)

    def _fill_silence(self) -> np.ndarray:
        now = self._clock()
        if now - self._last_arrival < IDLE_SECONDS or self._queue.qsize():
            return np.zeros(0, dtype=np.float32)
        frames = int((now - HOLDBACK_SECONDS - self._covered_until) * self.device.sample_rate)
        if frames <= 0:
            return np.zeros(0, dtype=np.float32)
        self.is_silent = True
        zeros = self._zeros(frames)
        # Advance by whole frames so rounding errors do not add up.
        self._covered_until += frames / self.device.sample_rate
        return zeros

    def _zeros(self, frames: int, count_as_silence: bool = True) -> np.ndarray:
        rate = self.device.sample_rate
        limit = int(MAX_FILL_SECONDS * rate)
        if frames > limit:
            self.stats.skipped_seconds += (frames - limit) / rate
        n = min(frames, limit)
        if count_as_silence:
            self.stats.silence_seconds += n / rate
        return np.zeros(n, dtype=np.float32)

    def _emit(self, audio, final: bool = False):
        out = self._resampler.process(audio)
        if final:
            out = np.concatenate([out, self._resampler.flush()])
        self._pending = np.concatenate([self._pending, out])
        size = max(1, STT_SAMPLE_RATE * self.config.chunk_ms // 1000)
        while len(self._pending) >= size or (final and len(self._pending)):
            chunk, self._pending = self._pending[:size], self._pending[size:]
            self.stats.chunks_out += 1
            self._sync_stats()
            yield chunk
        self._sync_stats()

    def _sync_stats(self) -> None:
        self.stats.blocks_dropped = self._queue.dropped_count
        self.stats.input_overflows = self._overflows
        self.stats.queue_peak = self._queue.peak_size

    def _check_health(self) -> None:
        if self._clock() < self._next_health:
            return
        self._next_health = self._clock() + HEALTH_SECONDS
        try:
            active = self._stream.is_active()
        except OSError as e:
            raise CaptureError(f"audio device error: {e}") from e
        if not active:
            raise CaptureError("audio stream stopped (device disconnected or changed?)")
