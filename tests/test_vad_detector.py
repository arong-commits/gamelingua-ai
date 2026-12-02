"""UtteranceDetector tests with made-up probabilities (no AI model: 'Mock/logic' tests)."""
import numpy as np

from gamelingua.audio.vad import FRAME_SAMPLES, FRAME_SECONDS, UtteranceDetector, VadStats
from gamelingua.config import Config

# 32ms frames: min_silence 480ms -> 15 frames, min_speech 256ms -> 8 frames, pad 192ms -> 6 frames
CFG = Config(vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=192, max_speech_seconds=10)
SPEECH, SILENCE = 0.9, 0.05


def run(probs, config=CFG, flush=True):
    det = UtteranceDetector(config, VadStats())
    out = []
    for i, p in enumerate(probs):
        out += det.feed(np.full(FRAME_SAMPLES, i, dtype=np.float32), p)  # frame value = its index
    if flush:
        out += det.flush()
    return out, det


def test_only_silence_gives_no_utterance():
    out, det = run([SILENCE] * 200)
    assert out == [] and det.stats.utterances == 0


def test_speech_start_and_end_times():
    # 50 silence, 30 speech, 50 silence  -> speech frames 50..79
    out, _ = run([SILENCE] * 50 + [SPEECH] * 30 + [SILENCE] * 50)
    assert len(out) == 1
    u = out[0]
    assert abs(u.start_time - (50 - 6) * FRAME_SECONDS) < 1e-6   # starts 6 pad frames early
    assert abs(u.end_time - (80 + 6) * FRAME_SECONDS) < 1e-6     # ends 6 pad frames late
    assert not u.forced_split


def test_audio_length_matches_times():
    out, _ = run([SILENCE] * 20 + [SPEECH] * 20 + [SILENCE] * 40)
    u = out[0]
    assert len(u.audio) == round(u.duration / FRAME_SECONDS) * FRAME_SAMPLES
    assert u.audio.dtype == np.float32


def test_short_silence_does_not_split_utterance():
    # a 10-frame pause (< 15) inside speech
    out, _ = run([SPEECH] * 20 + [SILENCE] * 10 + [SPEECH] * 20 + [SILENCE] * 40)
    assert len(out) == 1


def test_long_silence_splits_into_two_utterances():
    out, _ = run([SPEECH] * 20 + [SILENCE] * 40 + [SPEECH] * 20 + [SILENCE] * 40)
    assert len(out) == 2
    assert out[0].end_time <= out[1].start_time


def test_short_sound_is_discarded_and_counted():
    out, det = run([SILENCE] * 20 + [SPEECH] * 3 + [SILENCE] * 40)  # 3 frames < 8
    assert out == [] and det.stats.discarded_short == 1


def test_utterance_in_progress_is_emitted_on_flush():
    out, _ = run([SILENCE] * 10 + [SPEECH] * 30, flush=True)
    assert len(out) == 1
    out, _ = run([SILENCE] * 10 + [SPEECH] * 30, flush=False)
    assert out == []  # not finished yet without flush


def test_max_speech_length_forces_split():
    cfg = Config(max_speech_seconds=1.0, vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=0)
    out, det = run([SPEECH] * 100 + [SILENCE] * 30, config=cfg)  # 3.2s of continuous speech
    assert len(out) >= 3
    assert all(u.duration <= 1.0 + 1e-6 for u in out)
    assert all(u.forced_split for u in out[:-1])
    assert det.stats.forced_splits == len(out) - 1


def test_forced_split_pieces_do_not_overlap_or_lose_audio():
    cfg = Config(max_speech_seconds=1.0, vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=0)
    out, _ = run([SPEECH] * 90 + [SILENCE] * 30, config=cfg)
    for a, b in zip(out, out[1:]):
        assert abs(a.end_time - b.start_time) < 1e-6
    assert abs(sum(len(u.audio) for u in out[:-1]) / 16000 - sum(u.duration for u in out[:-1])) < 1e-6


def test_trailing_silence_is_trimmed_to_pad():
    out, _ = run([SPEECH] * 20 + [SILENCE] * 100)
    assert abs(out[0].duration - (20 + 6) * FRAME_SECONDS) < 1e-6


def test_hysteresis_keeps_utterance_during_weak_speech():
    # probabilities between neg_threshold (0.35) and threshold (0.5) are not silence
    out, _ = run([SPEECH] * 10 + [0.4] * 30 + [SPEECH] * 10 + [SILENCE] * 40)
    assert len(out) == 1


def test_stats_count_frames_and_utterances():
    _, det = run([SPEECH] * 20 + [SILENCE] * 40)
    assert det.stats.frames == 60 and det.stats.utterances == 1


def test_short_tail_after_forced_split_is_not_discarded():
    cfg = Config(max_speech_seconds=1.0, vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=0)
    out, det = run([SPEECH] * 100 + [SILENCE] * 30, config=cfg)  # tail = 7 frames (< 8)
    assert det.stats.discarded_short == 0
    assert abs(sum(u.duration for u in out) - 100 * FRAME_SECONDS) < 1e-6  # no audio lost
