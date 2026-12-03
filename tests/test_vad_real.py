"""REAL Silero VAD (bundled with faster-whisper) and real Whisper tests. Slow; needs a test WAV.

Environment variables:
  GAMELINGUA_TEST_WAV    English speech WAV (public domain or your own recording)
  GAMELINGUA_TEST_WORDS  comma-separated words expected in the transcription (STT test only)
  GAMELINGUA_MODEL_DIR   Whisper model cache folder (STT test only)
The VAD tests need no download (the Silero model ships inside faster-whisper).
Run: pytest -m slow
"""
import math
import os

import numpy as np
import pytest

from gamelingua.audio.preprocess import iter_wav_chunks, read_wav, to_stt_format
from gamelingua.audio.vad import FRAME_SAMPLES, FRAME_SECONDS, SileroClassifier, StreamingSegmenter
from gamelingua.config import Config

WAV = os.environ.get("GAMELINGUA_TEST_WAV")
pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not WAV or not os.path.isfile(WAV or ""),
                       reason="set GAMELINGUA_TEST_WAV to run real-model tests"),
]
SECOND = np.zeros(16000, dtype=np.float32)


def run_vad(audio, config=None):
    seg = StreamingSegmenter(config or Config())
    out = []
    for i in range(0, len(audio), 480):
        out += seg.process(audio[i:i + 480])
    return out + seg.flush(), seg.stats


@pytest.fixture(scope="module")
def speech():
    audio, rate = read_wav(WAV)
    return to_stt_format(audio, rate)


def test_real_vad_ignores_silence_and_noise():
    rng = np.random.default_rng(0)
    quiet_noise = (rng.normal(0, 0.003, 16000 * 3)).astype(np.float32)
    assert run_vad(np.zeros(16000 * 3, dtype=np.float32))[0] == []
    assert run_vad(quiet_noise)[0] == []


def test_real_vad_finds_speech_between_silences(speech):
    out, stats = run_vad(np.concatenate([SECOND, speech, SECOND]))
    assert len(out) >= 1
    assert out[0].start_time > 0.5 and out[-1].end_time < 1 + len(speech) / 16000 + 1.0
    assert stats.queue_dropped == 0


class RecordingClassifier(SileroClassifier):
    """Real Silero VAD that also keeps every probability the segmenter saw."""

    def __init__(self, warmup_frames):
        super().__init__(warmup_frames)
        self.probs = []

    def speech_probs(self, audio):
        probs = super().speech_probs(audio)
        self.probs += list(probs)
        return probs


def test_real_vad_max_length_cuts_continuous_speech(speech):
    # Repeat the file to at least 8s, so 3+ pieces are needed whatever the WAV length is.
    audio = np.tile(speech, max(3, math.ceil(8 * 16000 / len(speech))))
    config = Config(max_speech_seconds=2.0, vad_min_silence_ms=5000)
    classifier = RecordingClassifier(config.vad_warmup_frames)
    seg = StreamingSegmenter(config, classifier)
    out = seg.process(audio) + seg.flush()

    assert len(out) >= 3 and seg.stats.forced_splits >= 2
    assert all(u.duration <= 2.0 + 1e-6 for u in out)
    # No loss, no repeat: each piece is the original audio, and every speech frame is in a piece.
    padded = np.pad(audio, (0, -len(audio) % FRAME_SAMPLES))
    covered = np.zeros(len(padded) // FRAME_SAMPLES, dtype=bool)
    for u in out:
        first = round(u.start_time / FRAME_SECONDS)
        frames = slice(first, first + len(u.audio) // FRAME_SAMPLES)
        assert not covered[frames].any()
        covered[frames] = True
        assert np.array_equal(u.audio, padded[first * FRAME_SAMPLES:frames.stop * FRAME_SAMPLES])
    assert not (np.array(classifier.probs)[~covered] >= config.vad_threshold).any()


def test_real_vad_model_is_loaded_once():
    from faster_whisper.vad import get_vad_model
    from gamelingua.audio.vad import SileroClassifier
    a, b = SileroClassifier(), SileroClassifier()
    assert a._model is b._model is get_vad_model()


def test_real_vad_plus_real_whisper(speech, tmp_path):
    from gamelingua.stt.recognizer import Recognizer
    from gamelingua.stt.stream import transcribe_stream
    from tests.conftest import write_wav

    path = write_wav(tmp_path / "s.wav", np.concatenate([SECOND, speech, SECOND, speech, SECOND]))
    kwargs = {"stt_model_dir": os.environ["GAMELINGUA_MODEL_DIR"]} if "GAMELINGUA_MODEL_DIR" in os.environ else {}
    config = Config(speech_queue_size=100, **kwargs)
    res = transcribe_stream(iter_wav_chunks(path), config, Recognizer(config))
    text = " ".join(r.text for _, r in res.items).lower()
    assert res.items and not res.timed_out and res.stt_failed == 0
    for w in [w.strip().lower() for w in os.environ.get("GAMELINGUA_TEST_WORDS", "").split(",") if w.strip()]:
        assert w in text, f"'{w}' not in: {text}"
