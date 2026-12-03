"""VAD + STT integration with fake VAD and fake Whisper model (Mock tests)."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np

from gamelingua.audio.preprocess import iter_wav_chunks
from gamelingua.config import Config
from gamelingua.stt.recognizer import Recognizer
from gamelingua.stt.stream import transcribe_stream
from tests.test_vad_segmenter import CFG, EnergyClassifier, make_audio

AUDIO = make_audio([(1, False), (1, True), (1.5, False), (1, True), (1, False)])


def fake_model():
    model = MagicMock()
    model.transcribe.side_effect = lambda audio, **kw: (
        iter([SimpleNamespace(text=f"len={len(audio)}")]),
        SimpleNamespace(duration=len(audio) / 16000))
    return model


def chunks(audio, size=480):
    return (audio[i:i + size] for i in range(0, len(audio), size))


def test_utterances_reach_recognizer_in_order():
    model, loads = fake_model(), MagicMock()
    loads.return_value = model
    rec = Recognizer(Config(), model_factory=loads)
    res = transcribe_stream(chunks(AUDIO), CFG, rec, classifier=EnergyClassifier())
    assert len(res.items) == 2 and not res.timed_out and res.stt_failed == 0
    assert res.items[0][0].start_time < res.items[1][0].start_time
    assert res.items[0][1].text == f"len={len(res.items[0][0].audio)}"
    assert loads.call_count == 1  # one model for the whole stream


def test_stt_receives_float32_mono_16k_array():
    model = fake_model()
    rec = Recognizer(Config(), model_factory=lambda c: model)
    transcribe_stream(chunks(AUDIO), CFG, rec, classifier=EnergyClassifier())
    audio = model.transcribe.call_args.args[0]
    assert audio.dtype == np.float32 and audio.ndim == 1
    assert model.transcribe.call_args.kwargs["language"] == "en"


def test_stt_error_on_one_utterance_does_not_stop_stream():
    model = fake_model()
    ok = model.transcribe.side_effect
    calls = []

    def flaky(audio, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("decode error")
        return ok(audio, **kw)

    model.transcribe.side_effect = flaky
    rec = Recognizer(Config(), model_factory=lambda c: model)
    res = transcribe_stream(chunks(AUDIO), CFG, rec, classifier=EnergyClassifier())
    assert res.stt_failed == 1 and len(res.items) == 1


def test_full_speech_queue_loss_is_counted_and_stream_still_finishes():
    """STT is slow, queue holds 1: some utterances are dropped, but the run ends cleanly."""
    import time
    model = fake_model()
    inner = model.transcribe.side_effect
    model.transcribe.side_effect = lambda a, **kw: (time.sleep(0.3), inner(a, **kw))[1]
    many = make_audio([(0.5, True), (0.7, False)] * 6)
    cfg = Config(vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=96, speech_queue_size=1)
    res = transcribe_stream(chunks(many), cfg, Recognizer(cfg, model_factory=lambda c: model),
                            classifier=EnergyClassifier())
    assert res.stats.utterances == 6
    assert res.stats.queue_dropped >= 1
    assert len(res.items) + res.stats.queue_dropped == 6 and not res.timed_out


def test_wav_file_stream_simulation(make_wav):
    path = make_wav("a.wav", AUDIO)
    rec = Recognizer(Config(), model_factory=lambda c: fake_model())
    res = transcribe_stream(iter_wav_chunks(path, 30), CFG, rec, classifier=EnergyClassifier())
    assert len(res.items) == 2
