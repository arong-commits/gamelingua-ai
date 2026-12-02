import numpy as np
import pytest

from gamelingua.audio.preprocess import (STT_SAMPLE_RATE, AudioError, iter_wav_chunks,
                                         read_wav, resample, split_frames, to_mono,
                                         to_stt_format)


def tone(freq, rate, seconds=1.0):
    t = np.arange(int(rate * seconds)) / rate
    return (0.5 * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


# --- reading ---
def test_read_mono_wav(make_wav):
    path = make_wav("a.wav", tone(440, 16000, 0.5))
    audio, rate = read_wav(path)
    assert rate == 16000 and audio.dtype == np.float32 and audio.shape == (8000,)
    assert abs(audio).max() <= 1.0


def test_read_stereo_wav_keeps_channels(make_wav):
    stereo = np.stack([tone(440, 48000, 0.1), tone(880, 48000, 0.1)], axis=1)
    audio, rate = read_wav(make_wav("s.wav", stereo, rate=48000, channels=2))
    assert rate == 48000 and audio.shape == (4800, 2)


def test_read_8bit_wav(make_wav):
    audio, _ = read_wav(make_wav("b.wav", tone(440, 8000, 0.1), rate=8000, width=1))
    assert audio.shape == (800,) and abs(audio).max() <= 1.0


def test_missing_file_raises(tmp_path):
    with pytest.raises(AudioError):
        read_wav(tmp_path / "none.wav")


def test_non_wav_file_raises(tmp_path):
    p = tmp_path / "x.wav"
    p.write_bytes(b"this is not a wav file")
    with pytest.raises(AudioError):
        read_wav(p)


def test_unsupported_bit_depth_raises(make_wav):
    with pytest.raises(AudioError):
        read_wav(make_wav("c.wav", np.zeros(100), width=3))


# --- channel / sample rate conversion ---
def test_to_mono_averages_channels():
    stereo = np.array([[1.0, 0.0], [0.5, 0.5]], dtype=np.float32)
    np.testing.assert_allclose(to_mono(stereo), [0.5, 0.5])


def test_to_mono_keeps_mono():
    mono = np.ones(10, dtype=np.float32)
    assert to_mono(mono) is mono or np.array_equal(to_mono(mono), mono)


def test_resample_length_48k_to_16k():
    assert len(resample(np.zeros(48000, dtype=np.float32), 48000, 16000)) == 16000


def test_resample_upsample_length():
    assert len(resample(np.zeros(8000, dtype=np.float32), 8000, 16000)) == 16000


def test_resample_same_rate_is_noop():
    x = tone(440, 16000, 0.1)
    assert np.array_equal(resample(x, 16000, 16000), x)


def test_resample_keeps_in_band_tone():
    y = resample(tone(440, 48000), 48000, 16000)
    assert abs(rms(y[500:-500]) - rms(tone(440, 16000)[500:-500])) < 0.02


def test_resample_removes_out_of_band_tone():
    """12kHz is above the 8kHz Nyquist of the 16kHz output: it must be filtered, not aliased."""
    y = resample(tone(12000, 48000), 48000, 16000)
    assert rms(y[500:-500]) < 0.05


def test_to_stt_format_stereo_48k(make_wav):
    stereo = np.stack([tone(440, 48000), tone(440, 48000)], axis=1)
    audio, rate = read_wav(make_wav("s.wav", stereo, rate=48000, channels=2))
    out = to_stt_format(audio, rate)
    assert out.dtype == np.float32 and out.ndim == 1 and len(out) == STT_SAMPLE_RATE


# --- frame splitting ---
def test_split_frames_exact_multiple():
    frames = list(split_frames(np.arange(1024, dtype=np.float32), 512))
    assert len(frames) == 2 and all(len(f) == 512 for f in frames)


def test_split_frames_pads_last_frame():
    frames = list(split_frames(np.ones(700, dtype=np.float32), 512))
    assert len(frames) == 2 and len(frames[1]) == 512
    assert frames[1][188:].sum() == 0 and frames[1][:188].sum() == 188


def test_split_frames_can_drop_last_frame():
    assert len(list(split_frames(np.ones(700, dtype=np.float32), 512, pad_last=False))) == 1


def test_split_frames_rejects_bad_size():
    with pytest.raises(ValueError):
        list(split_frames(np.ones(10), 0))


# --- stream simulation ---
def test_iter_wav_chunks_sizes_and_total(make_wav):
    path = make_wav("a.wav", tone(440, 16000, 1.0))
    chunks = list(iter_wav_chunks(path, chunk_ms=30))
    assert all(len(c) == 480 for c in chunks[:-1])
    assert sum(len(c) for c in chunks) == 16000


def test_iter_wav_chunks_converts_format(make_wav):
    stereo = np.stack([tone(440, 48000, 0.5)] * 2, axis=1)
    path = make_wav("s.wav", stereo, rate=48000, channels=2)
    assert sum(len(c) for c in iter_wav_chunks(path)) == 8000
