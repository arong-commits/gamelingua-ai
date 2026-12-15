"""StreamingSegmenter tests with a fake classifier (energy-based, no AI model)."""
import numpy as np
import pytest

from gamelingua.audio.vad import FRAME_SAMPLES, StreamingSegmenter
from gamelingua.config import Config
from gamelingua.utils.queue_utils import BoundedQueue

CFG = Config(vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=96, vad_block_frames=4)


class EnergyClassifier:
    """Fake VAD: a frame with loud samples is 'speech'. Records the block sizes it receives."""

    def __init__(self):
        self.calls = []

    def speech_probs(self, audio):
        assert len(audio) % FRAME_SAMPLES == 0
        self.calls.append(len(audio) // FRAME_SAMPLES)
        frames = np.asarray(audio).reshape(-1, FRAME_SAMPLES)
        return (np.abs(frames).max(axis=1) > 0.1).astype(float)


def make_audio(pattern):
    """pattern: [(seconds, loud?), ...] -> float32 16kHz audio"""
    rng = np.random.default_rng(0)
    parts = [(rng.uniform(-0.5, 0.5, int(16000 * s)) if loud else np.zeros(int(16000 * s)))
             for s, loud in pattern]
    return np.concatenate(parts).astype(np.float32)


def feed(seg, audio, chunk):
    out = []
    for i in range(0, len(audio), chunk):
        out += seg.process(audio[i:i + chunk])
    return out + seg.flush()


AUDIO = make_audio([(1, False), (1, True), (1.5, False), (1, True), (1, False)])


def test_two_utterances_found_with_30ms_chunks():
    out = feed(StreamingSegmenter(CFG, EnergyClassifier()), AUDIO, 480)
    assert len(out) == 2
    assert 0.8 < out[0].start_time < 1.0 and 2.0 < out[0].end_time < 2.3
    assert 3.3 < out[1].start_time < 3.6


def test_result_does_not_depend_on_chunk_size():
    results = []
    for chunk in (100, 480, 512, 4000):
        out = feed(StreamingSegmenter(CFG, EnergyClassifier()), AUDIO, chunk)
        results.append([(round(u.start_time, 3), round(u.end_time, 3)) for u in out])
    assert all(r == results[0] for r in results)


def test_frames_are_classified_in_blocks():
    clf = EnergyClassifier()
    feed(StreamingSegmenter(CFG, clf), AUDIO, 480)
    assert clf.calls[0] == CFG.vad_block_frames
    assert all(n <= CFG.vad_block_frames for n in clf.calls)


def test_silence_only_gives_nothing():
    out = feed(StreamingSegmenter(CFG, EnergyClassifier()), make_audio([(3, False)]), 480)
    assert out == []


def test_utterances_are_pushed_to_queue():
    q = BoundedQueue("speech_queue", 10)
    out = feed(StreamingSegmenter(CFG, EnergyClassifier(), out_queue=q), AUDIO, 480)
    assert q.qsize() == len(out) == 2
    assert q.get().start_time == out[0].start_time


def test_full_queue_drops_oldest_and_counts_loss(caplog):
    q = BoundedQueue("speech_queue", 1)
    seg = StreamingSegmenter(CFG, EnergyClassifier(), out_queue=q)
    with caplog.at_level("INFO"):
        out = feed(seg, AUDIO, 480)
    assert len(out) == 2 and q.qsize() == 1
    assert seg.stats.queue_dropped == 1 == q.dropped_count
    assert q.get().start_time == out[1].start_time  # newest kept
    assert "queue_dropped=1" in caplog.text


def test_summary_log_has_processing_time_and_counts(caplog):
    with caplog.at_level("INFO"):
        feed(StreamingSegmenter(CFG, EnergyClassifier()), AUDIO, 480)
    assert "vad_time=" in caplog.text and "utterances=2" in caplog.text
    assert "discarded_short=0" in caplog.text


def test_max_length_applies_in_stream():
    cfg = Config(max_speech_seconds=1.0, vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=0)
    seg = StreamingSegmenter(cfg, EnergyClassifier())
    out = feed(seg, make_audio([(3.5, True), (1, False)]), 480)
    assert len(out) >= 3 and seg.stats.forced_splits >= 2
    assert all(u.duration <= 1.0 + 1e-6 for u in out)


# min silence longer than the max length: silence alone can never end an utterance before a split
SPLIT_CFG = Config(max_speech_seconds=1.0, vad_min_silence_ms=5000, vad_min_speech_ms=256, vad_pad_ms=96)


def test_silent_rest_after_forced_split_is_not_emitted():
    seg = StreamingSegmenter(SPLIT_CFG, EnergyClassifier())
    out = feed(seg, make_audio([(1.5, True), (8, False)]), 480)
    assert len(out) == 2 == seg.stats.forced_splits
    assert all(np.abs(u.audio).max() > 0.1 for u in out)


def test_short_rest_after_forced_split_is_flushed_without_loss():
    audio = make_audio([(2.05, True)])  # 2 full windows + a rest shorter than min speech
    seg = StreamingSegmenter(SPLIT_CFG, EnergyClassifier())
    out = feed(seg, audio, 480)
    assert [u.forced_split for u in out] == [True, True, False]
    joined = np.concatenate([u.audio for u in out])
    assert np.array_equal(joined[:len(audio)], audio)  # nothing lost, nothing repeated
    assert len(joined) - len(audio) < FRAME_SAMPLES    # only the zero padding of the last frame


def test_speech_after_long_silence_following_forced_split_is_found():
    audio = make_audio([(1.5, True), (4, False), (0.5, True)])
    out = feed(StreamingSegmenter(SPLIT_CFG, EnergyClassifier()), audio, 480)
    assert len(out) == 3
    assert 5.3 < out[-1].start_time <= 5.5 and out[-1].end_time >= 6.0


# --- release_stream_time: stream position where the VAD block that emitted an utterance ended ---
def _cfg_with_pad(pad_ms):
    return Config(vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=pad_ms, vad_block_frames=4)


def test_release_stream_time_is_block_aligned_and_not_before_speech_end():
    out = feed(StreamingSegmenter(CFG, EnergyClassifier()), AUDIO, 480)
    block_seconds = CFG.vad_block_frames * FRAME_SAMPLES / 16000
    assert len(out) == 2
    for utt in out:
        assert utt.release_stream_time is not None
        blocks = utt.release_stream_time / block_seconds
        assert blocks == pytest.approx(round(blocks), abs=1e-6)
        assert utt.release_stream_time >= utt.speech_end_time - 1e-9


def test_release_stream_time_does_not_depend_on_padding():
    results = []
    for pad_ms in (0, 96, 192):
        out = feed(StreamingSegmenter(_cfg_with_pad(pad_ms), EnergyClassifier()), AUDIO, 480)
        assert all(u.release_stream_time is not None for u in out)
        results.append([(round(u.speech_end_time, 6), round(u.release_stream_time, 6)) for u in out])
    assert results[0] == results[1] == results[2]


def test_release_stream_time_of_flushed_utterance_is_end_of_padded_stream():
    seg = StreamingSegmenter(CFG, EnergyClassifier())
    out = feed(seg, make_audio([(1, False), (1, True)]), 480)  # speech runs until the stream ends
    assert len(out) == 1
    assert out[0].release_stream_time == pytest.approx(seg.stats.frames * FRAME_SAMPLES / 16000)


def test_release_stream_time_is_set_before_the_utterance_is_queued():
    q = BoundedQueue("speech_queue", 10)
    feed(StreamingSegmenter(CFG, EnergyClassifier(), out_queue=q), AUDIO, 480)
    assert q.get().release_stream_time is not None
