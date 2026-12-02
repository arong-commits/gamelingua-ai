"""Audio preprocessing: read WAV, convert to the STT format, split into frames.

STT format = 16kHz, mono, float32 in [-1, 1] (the input format of Whisper and Silero VAD).
Uses only the standard library (`wave`) and numpy.
"""
import time
import wave
from pathlib import Path

import numpy as np

STT_SAMPLE_RATE = 16000


class AudioError(Exception):
    """The audio file is missing, not a WAV, or in an unsupported format."""


def read_wav(path):
    """Read a PCM WAV file. Return (audio, sample_rate).

    `audio` is float32 in [-1, 1], shape (samples,) for mono or (samples, channels).
    """
    path = Path(path)
    if not path.is_file():
        raise AudioError(f"audio file not found: {path}")
    try:
        with wave.open(str(path), "rb") as f:
            channels, width = f.getnchannels(), f.getsampwidth()
            rate, raw = f.getframerate(), f.readframes(f.getnframes())
    except (wave.Error, EOFError) as e:
        raise AudioError(f"not a readable PCM WAV file: {path.name} ({e})") from e
    if width == 1:      # 8-bit WAV is unsigned
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise AudioError(f"unsupported sample width: {width * 8}-bit")
    if channels > 1:
        data = data.reshape(-1, channels)
    return data, rate


def to_mono(audio):
    """Average the channels. Mono input is returned unchanged."""
    audio = np.asarray(audio, dtype=np.float32)
    return audio if audio.ndim == 1 else audio.mean(axis=1)


def resample(audio, src_rate, dst_rate, taps=101):
    """Resample a mono signal. Uses a low-pass filter first when downsampling (avoids aliasing),
    then linear interpolation. Good enough for speech; not for music.

    Note: filtering has small edge effects, so convert a whole file/buffer at once.
    """
    audio = np.asarray(audio, dtype=np.float32)
    if src_rate == dst_rate or len(audio) == 0:
        return audio
    if dst_rate < src_rate:
        cutoff = 0.45 * dst_rate / src_rate          # in cycles per source sample
        n = np.arange(taps) - (taps - 1) / 2
        kernel = 2 * cutoff * np.sinc(2 * cutoff * n) * np.hamming(taps)
        kernel /= kernel.sum()
        audio = np.convolve(audio, kernel, mode="same").astype(np.float32)
    n_out = int(round(len(audio) * dst_rate / src_rate))
    positions = np.arange(n_out) * (src_rate / dst_rate)
    return np.interp(positions, np.arange(len(audio)), audio).astype(np.float32)


def to_stt_format(audio, sample_rate):
    """Any channels / sample rate -> 16kHz mono float32."""
    return resample(to_mono(audio), sample_rate, STT_SAMPLE_RATE).astype(np.float32)


def split_frames(audio, frame_samples, pad_last=True):
    """Yield fixed-size frames. The last short frame is zero-padded (or dropped if pad_last=False)."""
    if frame_samples < 1:
        raise ValueError("frame_samples must be >= 1")
    for start in range(0, len(audio), frame_samples):
        frame = audio[start:start + frame_samples]
        if len(frame) < frame_samples:
            if not pad_last:
                return
            frame = np.pad(frame, (0, frame_samples - len(frame)))
        yield frame


def iter_wav_chunks(path, chunk_ms=30, realtime=False):
    """Simulate a live audio stream from a WAV file (used instead of WASAPI on Linux).

    Yields 16kHz mono chunks of `chunk_ms`. With realtime=True it sleeps so chunks arrive
    at the speed of real audio.
    """
    audio, rate = read_wav(path)
    audio = to_stt_format(audio, rate)
    chunk_samples = max(1, int(STT_SAMPLE_RATE * chunk_ms / 1000))
    for start in range(0, len(audio), chunk_samples):
        yield audio[start:start + chunk_samples]
        if realtime:
            time.sleep(chunk_ms / 1000)
