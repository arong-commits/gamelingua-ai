"""Benchmark tools with fake models (no AI model, no audio device)."""
import json
import wave
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from gamelingua.benchmark import run as bench
from gamelingua.benchmark.probe import WhisperProbe
from gamelingua.benchmark.wer import word_errors
from tests.test_integration import fake_recognizer, fake_translator
from tests.test_vad_segmenter import CFG, EnergyClassifier, make_audio


@pytest.mark.parametrize("reference, hypothesis, expected", [
    ("Bye bye.", "bye, BYE", (0, 2)),
    ("rotate to B site", "locate to be safe", (3, 4)),
    ("two enemies", "two big enemies now", (2, 2)),
    ("nice one", "", (2, 2)),
])
def test_word_errors(reference, hypothesis, expected):
    assert word_errors(reference, hypothesis) == expected


def test_probe_counts_decoding_attempts_and_forwards_other_attributes():
    inner = MagicMock()
    inner.is_multilingual = False
    inner.generate.return_value = [SimpleNamespace(sequences_ids=[[1, 2, 3]], scores=[-2.0],
                                                   no_speech_prob=0.1)]
    model = SimpleNamespace(model=inner)
    probe = WhisperProbe()
    probe.attach(model)
    model.model.encode("features")
    model.model.generate("out", beam_size=1)
    model.model.generate("out", sampling_temperature=0.2)
    summary = probe.summary()
    assert model.model.is_multilingual is False
    assert (summary["encoder_calls"], summary["decode_calls"], summary["fallback_attempts"]) == (1, 2, 1)
    assert summary["attempts"][0]["avg_logprob"] == pytest.approx(-1.5)
    probe.reset()
    assert probe.summary()["decode_calls"] == 0


def write_wav(path, audio):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


@pytest.fixture
def items(tmp_path):
    write_wav(tmp_path / "a.wav", make_audio([(0.5, False), (1, True)]))
    manifest = {"items": [{"id": "a", "wav": "a.wav", "reference": "hello team"},
                          {"id": "t", "text": "Bye bye."}]}
    (tmp_path / "m.json").write_text(json.dumps(manifest), "utf-8")
    return bench.load_manifest(tmp_path / "m.json")


def probed(texts):
    return bench.ProbedRecognizer(fake_recognizer(texts)[0], WhisperProbe())


@pytest.mark.parametrize("bad", [
    {"items": []},
    {"items": [{"id": "a"}]},
    {"items": [{"id": "a", "text": "x", "wav": "y"}]},
    {"items": [{"id": "a", "text": "x"}, {"id": "a", "text": "y"}]},
])
def test_bad_manifest_is_rejected(tmp_path, bad):
    (tmp_path / "m.json").write_text(json.dumps(bad), "utf-8")
    with pytest.raises(ValueError):
        bench.load_manifest(tmp_path / "m.json")


def test_isolated_run_reports_wer_and_translation_only_items(items):
    records = bench.run_isolated(items, CFG, probed(["hello tea", "hello team"]), fake_translator()[0],
                                 repeat=2, classifier_factory=EnergyClassifier)
    assert [r["item"] for r in records] == ["a", "t", "a", "t"]
    assert all(r["status"] == "ok" for r in records) and "stt" not in records[1]
    summary = bench.summarize(items, records)
    assert summary["wer"]["errors"] == 1 and summary["wer"]["reference_words"] == 4
    assert summary["stt"]["count"] == 2 and summary["translation"]["count"] == 4
    assert summary["vad_wait"] is None


def test_realtime_run_measures_waits(items):
    records, queues = bench.run_realtime(items, CFG, probed(["hello team"]), fake_translator()[0],
                                         repeat=1, classifier_factory=EnergyClassifier)
    assert [(r["item"], r["status"]) for r in records] == [("a", "ok")]
    assert 0.2 < records[0]["vad_wait"] < 1.5 and records[0]["latency"] >= records[0]["vad_wait"]
    assert records[0]["diagnostics"] is not None and queues["unfinished"] == 0


def test_options_are_only_overridden_when_given():
    assert bench.stt_overrides(bench.parse_args(["m.json"])) == {}
    args = bench.parse_args(["m.json", "--temperature", "0", "--condition-on-previous-text", "off"])
    assert bench.stt_overrides(args) == {"temperature": [0.0], "condition_on_previous_text": False}
