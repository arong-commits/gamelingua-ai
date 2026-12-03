"""Loopback capture tests with a fake PyAudio and a fake clock (no audio device needed)."""
import logging
import sys
import threading
import wave

import numpy as np
import pytest

from gamelingua.audio import capture_cli
from gamelingua.audio.capture import (CaptureError, LoopbackCapture, LoopbackDevice,
                                      StreamResampler, list_loopback_devices, select_device)
from gamelingua.audio.preprocess import resample
from gamelingua.config import Config

RATE = 48000
BLOCK = 1440  # 30ms at 48kHz


class FakeStream:
    def __init__(self, callback):
        self.callback, self.active, self.stopped, self.closed = callback, True, False, False

    def is_active(self):
        return self.active

    def stop_stream(self):
        self.stopped = True

    def close(self):
        self.closed = True

    def push(self, value=1000, frames=BLOCK, status=0):
        data = np.full(frames * 2, value, dtype="<i2").tobytes()  # stereo
        return self.callback(data, frames, {}, status)


class FakePyAudio:
    """Plays the role of both the pyaudiowpatch module and its PyAudio instance."""
    paInt16, paContinue, paInputOverflow = 8, 0, 2

    def __init__(self, open_error=None):
        self.open_error, self.stream, self.terminated = open_error, None, 0
        self.infos = [
            {"index": 10, "name": "Speakers [Loopback]", "maxInputChannels": 2,
             "defaultSampleRate": 48000.0},
            {"index": 11, "name": "Headset [Loopback]", "maxInputChannels": 2,
             "defaultSampleRate": 44100.0},
        ]

    def PyAudio(self):
        return self

    def get_default_wasapi_loopback(self):
        return self.infos[0]

    def get_loopback_device_info_generator(self):
        return iter(self.infos)

    def open(self, **kwargs):
        if self.open_error:
            raise self.open_error
        self.stream = FakeStream(kwargs["stream_callback"])
        return self.stream

    def terminate(self):
        self.terminated += 1


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def make(config=Config(), device=None):
    fake, clock = FakePyAudio(), Clock()
    cap = LoopbackCapture(config, device, pyaudio_module=fake, clock=clock)
    cap.start()
    return cap, fake, clock


def take(cap):
    return cap._take(cap._queue.get(timeout=0))


# ----- devices -----
def test_list_devices_marks_default_and_releases_pyaudio():
    fake = FakePyAudio()
    devices = list_loopback_devices(fake)
    assert [(d.index, d.is_default) for d in devices] == [(10, True), (11, False)]
    assert fake.terminated == 1


@pytest.mark.parametrize("spec,index", [(None, 10), ("11", 11), ("headset", 11)])
def test_select_device(spec, index):
    assert select_device(list_loopback_devices(FakePyAudio()), spec).index == index


@pytest.mark.parametrize("spec", ["99", "nothing", "loopback"])  # missing, missing, ambiguous
def test_select_device_errors(spec):
    with pytest.raises(CaptureError):
        select_device(list_loopback_devices(FakePyAudio()), spec)


def test_select_device_without_devices_or_default():
    with pytest.raises(CaptureError):
        select_device([])
    with pytest.raises(CaptureError):
        select_device([LoopbackDevice(1, "x", 2, 48000)])


def test_missing_library_gives_capture_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyaudiowpatch", None)  # like Linux: import fails
    with pytest.raises(CaptureError, match="not available"):
        list_loopback_devices()


def test_open_failure_releases_pyaudio():
    fake = FakePyAudio(open_error=OSError("Invalid device"))
    with pytest.raises(CaptureError, match="cannot open"):
        LoopbackCapture(Config(), pyaudio_module=fake).start()
    assert fake.terminated == 1


# ----- resampling -----
@pytest.mark.parametrize("rate", [48000, 44100, 96000, 8000, 16000])
def test_stream_resampler_matches_whole_conversion(rate):
    rng = np.random.default_rng(0)
    audio = rng.uniform(-0.5, 0.5, rate * 2).astype(np.float32)
    streamer, parts, start = StreamResampler(rate), [], 0
    while start < len(audio):
        size = int(rng.integers(1, 3000))
        parts.append(streamer.process(audio[start:start + size]))
        start += size
    parts.append(streamer.flush())
    out, whole = np.concatenate(parts), resample(audio, rate, 16000)
    assert len(out) == len(whole) == 32000  # no samples gained or lost
    np.testing.assert_allclose(out, whole, atol=1e-5)


# ----- time axis -----
def test_block_is_converted_to_mono_float():
    cap, fake, clock = make()
    clock.now = 0.03
    assert fake.stream.push(value=16384) == (None, fake.paContinue)
    audio = take(cap)
    assert audio.shape == (BLOCK,)
    np.testing.assert_allclose(audio, 0.5)


def test_silence_is_filled_and_not_duplicated_when_audio_returns():
    cap, fake, clock = make()
    clock.now = 1.0
    silence = cap._fill_silence()
    assert cap.is_silent and len(silence) == int(0.9 * RATE)  # newest 0.1s is held back
    fake.stream.push()
    audio = take(cap)
    assert not cap.is_silent
    assert len(silence) + len(audio) == pytest.approx(RATE * 1.0, abs=2)
    assert cap.stats.overlap_seconds == 0


def test_no_fill_for_timing_jitter_while_audio_flows():
    cap, fake, clock = make()
    total = 0
    for arrival in (0.03, 0.06, 0.15, 0.151, 0.152, 0.18):  # late callback, then a burst
        clock.now = arrival
        assert len(cap._fill_silence()) == 0
        fake.stream.push()
        total += len(take(cap))
    assert total == 6 * BLOCK and cap.stats.silence_seconds == 0


def test_long_silence_does_not_drift():
    cap, _, clock = make()
    total = 0
    for step in range(1, 20001):  # 1000s polled every 50ms
        clock.now = step * 0.05
        total += len(cap._fill_silence())
    assert total == pytest.approx((1000 - 0.1) * RATE, abs=2)


def test_late_block_after_fill_is_kept_and_counted_as_overlap():
    cap, fake, clock = make()
    clock.now = 0.2
    fake.stream.push()          # arrived at 0.2 ...
    block = cap._queue.get(timeout=0)
    clock.now = 1.0
    cap._fill_silence()         # ... but processed after zeros already covered up to 0.9
    assert len(cap._take(block)) == BLOCK
    assert cap.stats.overlap_seconds == pytest.approx(0.03)


def test_one_fill_is_limited():
    cap, _, clock = make()
    clock.now = 100.0
    assert len(cap._fill_silence()) == 2 * RATE
    assert cap.stats.skipped_seconds == pytest.approx(97.9)


# ----- queue, errors, shutdown -----
def test_queue_overflow_is_bounded_counted_and_keeps_time_axis(caplog):
    cap, fake, clock = make(Config(audio_queue_size=3))
    with caplog.at_level(logging.WARNING):
        for i in range(1, 11):
            clock.now = i * 0.03
            fake.stream.push(status=fake.paInputOverflow if i == 1 else 0)
    assert not caplog.records            # nothing is logged inside the callback
    assert cap._queue.qsize() == 3
    total = sum(len(take(cap)) for _ in range(3))
    cap._sync_stats()
    assert cap.stats.blocks_dropped == 7 and cap.stats.input_overflows == 1
    assert cap.stats.lost_seconds == pytest.approx(7 * 0.03)
    assert total == 10 * BLOCK and cap.stats.silence_seconds == 0


def test_chunks_drains_queue_on_stop():
    cap, fake, clock = make()
    for i in range(1, 11):
        clock.now = i * 0.03
        fake.stream.push()
    stop = threading.Event()
    stop.set()
    chunks = list(cap.chunks(stop_event=stop))
    assert fake.stream.stopped
    assert [len(c) for c in chunks] == [480] * 10
    cap.close()
    cap.close()  # safe twice
    assert fake.stream.closed and fake.terminated == 1


def test_silent_stream_is_not_an_error_and_ends_on_duration():
    fake = FakePyAudio()
    with LoopbackCapture(Config(), pyaudio_module=fake) as cap:
        samples = sum(len(c) for c in cap.chunks(duration=0.8))
    assert 0.6 * 16000 <= samples <= 0.9 * 16000
    assert cap.stats.blocks_received == 0 and fake.stream.closed


def test_inactive_stream_is_a_device_error():
    fake = FakePyAudio()
    with pytest.raises(CaptureError, match="stream stopped"):
        with LoopbackCapture(Config(), pyaudio_module=fake) as cap:
            fake.stream.active = False
            list(cap.chunks(duration=3))
    assert fake.stream.closed and fake.terminated == 1


# ----- CLI -----
@pytest.mark.parametrize("save", [False, True])
def test_cli_saves_audio_only_when_requested(tmp_path, monkeypatch, save):
    fake = FakePyAudio()
    monkeypatch.setitem(sys.modules, "pyaudiowpatch", fake)
    monkeypatch.setattr(capture_cli, "setup_logging", lambda *a: None)
    monkeypatch.chdir(tmp_path)
    args = ["--seconds", "0.5"] + (["--save", "out.wav"] if save else [])
    assert capture_cli.main(args) == 0
    assert [p.name for p in tmp_path.iterdir()] == (["out.wav"] if save else [])
    if save:
        with wave.open("out.wav", "rb") as f:
            assert (f.getframerate(), f.getnchannels(), f.getsampwidth()) == (16000, 1, 2)
            assert f.getnframes() > 0
        assert capture_cli.main(args) == 1  # an existing file is not overwritten
