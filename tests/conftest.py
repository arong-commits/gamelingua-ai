import wave

import numpy as np
import pytest


def write_wav(path, audio, rate=16000, channels=1, width=2):
    """Write float audio in [-1, 1] as a PCM WAV (test helper)."""
    audio = np.asarray(audio, dtype=np.float32)
    if width == 2:
        raw = (audio * 32767).astype("<i2").tobytes()
    elif width == 1:
        raw = (audio * 127 + 128).astype(np.uint8).tobytes()
    elif width == 3:
        raw = b"\x00\x00\x00" * audio.size  # 24-bit silence (unsupported by our reader)
    else:
        raise ValueError(width)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(channels)
        f.setsampwidth(width)
        f.setframerate(rate)
        f.writeframes(raw)
    return path


@pytest.fixture
def make_wav(tmp_path):
    def _make(name, audio, **kwargs):
        return write_wav(tmp_path / name, audio, **kwargs)
    return _make
