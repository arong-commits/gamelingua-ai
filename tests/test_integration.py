"""VAD + STT + translation integration with fake VAD, Whisper and translation (Mock tests)."""
import logging
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from gamelingua.audio.preprocess import iter_wav_chunks
from gamelingua.config import Config
from gamelingua.integration import cli
from gamelingua.integration.stream import (EMPTY, OK, STT_FAILED, TRANSLATION_FAILED,
                                           translate_stream)
from gamelingua.stt.recognizer import ModelLoadError, Recognizer
from gamelingua.translation.translator import Translator
from tests.test_vad_segmenter import CFG, EnergyClassifier, make_audio

AUDIO = make_audio([(1, False), (1, True), (1.5, False), (1, True), (1, False)])  # 2 utterances


def chunks(audio, size=480):
    return (audio[i:i + size] for i in range(0, len(audio), size))


def fake_recognizer(texts, config=CFG, delay=0.0):
    """Recognizer whose fake model returns `texts` one by one (an Exception item is raised)."""
    remaining = list(texts)

    def transcribe(audio, **kw):
        time.sleep(delay)
        text = remaining.pop(0)
        if isinstance(text, Exception):
            raise text
        return iter([SimpleNamespace(text=text)]), SimpleNamespace(duration=len(audio) / 16000)

    model = MagicMock()
    model.transcribe.side_effect = transcribe
    factory = MagicMock(return_value=model)
    return Recognizer(config, model_factory=factory), factory


def fake_translator(translate=lambda text: f"번역:{text}", config=CFG):
    backend = MagicMock()
    backend.translate.side_effect = translate
    factory = MagicMock(return_value=backend)
    return Translator(config, backend_factory=factory), factory


def run(texts, translate=lambda text: f"번역:{text}", audio=AUDIO, config=CFG, **kwargs):
    return translate_stream(chunks(audio), config, fake_recognizer(texts, config)[0],
                            fake_translator(translate, config)[0],
                            classifier=EnergyClassifier(), **kwargs)


def test_speech_is_recognized_and_translated_in_order():
    seen = []
    res = run(["first line", "second line"], on_segment=seen.append)
    assert [s.status for s in res.segments] == [OK, OK] and not res.timed_out
    assert [s.source_text for s in res.segments] == ["first line", "second line"]
    assert [s.translated_text for s in res.segments] == ["번역:first line", "번역:second line"]
    assert res.segments[0].start_time < res.segments[1].start_time
    assert len(seen) == 2


def test_models_are_loaded_once_and_reused_across_runs():
    recognizer, stt_factory = fake_recognizer(["a b"] * 4)
    translator, mt_factory = fake_translator()
    for _ in range(2):
        translate_stream(chunks(AUDIO), CFG, recognizer, translator, classifier=EnergyClassifier())
    assert stt_factory.call_count == 1 and mt_factory.call_count == 1


def test_timings_are_measured_separately():
    def slow_translate(text):
        time.sleep(0.05)
        return "번역"

    recognizer = fake_recognizer(["a", "b"], delay=0.1)[0]
    res = translate_stream(chunks(AUDIO), CFG, recognizer, fake_translator(slow_translate)[0],
                           classifier=EnergyClassifier())
    for s in res.segments:
        assert s.stt_seconds >= 0.09 and s.translation_seconds >= 0.04
        assert s.total_seconds >= s.stt_seconds + s.translation_seconds
    assert res.elapsed_seconds >= 0.2


def test_empty_stt_result_is_not_translated():
    translator, _ = fake_translator()
    res = translate_stream(chunks(AUDIO), CFG, fake_recognizer(["   ", "hello"])[0], translator,
                           classifier=EnergyClassifier())
    assert [s.status for s in res.segments] == [EMPTY, OK]
    assert translator.load_model().translate.call_count == 1


@pytest.mark.parametrize("audio", [np.zeros(0, dtype=np.float32), make_audio([(2, False)])])
def test_audio_without_speech_finishes_with_no_segments(audio):
    res = run([], audio=audio)
    assert res.segments == [] and res.stats.utterances == 0 and not res.timed_out


def test_stt_failure_skips_only_that_utterance():
    res = run([RuntimeError("decode"), "hello"])
    assert [s.status for s in res.segments] == [STT_FAILED, OK]
    assert res.segments[0].error == "TranscriptionError"


def test_translation_failure_keeps_english_and_continues():
    def flaky(text):
        if text == "first":
            raise RuntimeError("boom")
        return "번역"

    res = run(["first", "second"], flaky)
    assert [s.status for s in res.segments] == [TRANSLATION_FAILED, OK]
    assert res.segments[0].source_text == "first" and res.segments[0].translated_text == ""
    assert res.segments[0].error == "InferenceError"


@pytest.mark.parametrize("text, translated, error", [
    ("123 456", "번역", "InvalidInputError"),   # no English letters
    ("hello", "  ", "EmptyTranslation"),
])
def test_untranslatable_input_or_empty_output_is_a_failure(text, translated, error):
    res = run([text, text], lambda t: translated)
    assert [(s.status, s.error) for s in res.segments] == [(TRANSLATION_FAILED, error)] * 2


def test_model_load_failure_is_raised_before_the_stream_starts():
    def broken(config):
        raise OSError("no model")

    consumed = []
    with pytest.raises(ModelLoadError):
        translate_stream((consumed.append(c) or c for c in chunks(AUDIO)), CFG,
                         Recognizer(CFG, model_factory=broken), fake_translator()[0],
                         classifier=EnergyClassifier())
    assert consumed == []


def test_full_text_queue_drops_are_counted_and_run_ends():
    many = make_audio([(0.5, True), (0.7, False)] * 6)
    cfg = Config(vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=96,
                 speech_queue_size=100, text_queue_size=1)

    def slow(text):
        time.sleep(0.3)
        return "번역"

    res = run(["x y"] * 6, slow, audio=many, config=cfg)
    assert res.stats.utterances == 6 and res.text_dropped >= 1 and not res.timed_out
    assert len(res.segments) + res.speech_dropped + res.text_dropped == 6


def test_spoken_text_is_never_logged(caplog):
    def leaky(text):
        if "secret" in text:
            raise RuntimeError(f"cannot translate {text}")  # message echoes the speech
        return "비밀번역"

    caplog.set_level(logging.DEBUG)
    run([RuntimeError("secret words"), "secret phrase"], leaky)
    run(["public words", "more words"], leaky)
    for word in ("secret", "public words", "more words", "비밀번역"):
        assert word not in caplog.text


@pytest.fixture
def cli_env(monkeypatch, tmp_path, make_wav):
    """Run the CLI with fake models; logs go to a temporary folder."""
    def setup(texts, translate=lambda t: "안녕", audio=AUDIO):
        config_file = tmp_path / "config.json"
        config_file.write_text('{"log_dir": "%s"}' % (tmp_path / "logs").as_posix(), "utf-8")
        monkeypatch.setattr(cli, "Recognizer", lambda c: fake_recognizer(texts, c)[0])
        monkeypatch.setattr(cli, "Translator", lambda c: fake_translator(translate, c)[0])
        monkeypatch.setattr("gamelingua.audio.vad.SileroClassifier", lambda warmup: EnergyClassifier())
        return [str(make_wav("a.wav", audio)), "--config", str(config_file)]

    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield setup
    for handler in list(root.handlers):  # undo setup_logging
        root.removeHandler(handler)
        handler.close()
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level)


@pytest.mark.parametrize("extra", [[], ["--realtime"]])
def test_cli_prints_text_and_timings_without_logging_speech(cli_env, capsys, tmp_path, extra):
    assert cli.main(cli_env(["hello team", "rotate now"]) + extra) == 0
    out = capsys.readouterr().out
    assert "EN: hello team" in out and "KO: 안녕" in out
    assert "STT sum" in out and "translation sum" in out and "whole stream" in out
    log = (tmp_path / "logs" / "app.log").read_text("utf-8")
    assert "status=ok" in log and "hello team" not in log and "안녕" not in log


def test_cli_returns_1_for_silence(cli_env, capsys):
    assert cli.main(cli_env([], audio=make_audio([(2, False)]))) == 1
    assert "no speech detected" in capsys.readouterr().err


def test_cli_returns_1_when_translation_fails(cli_env, capsys):
    def broken(text):
        raise RuntimeError("boom")

    assert cli.main(cli_env(["hello", "again"], broken)) == 1
    assert "translation failed" in capsys.readouterr().out


def test_cli_missing_file(capsys):
    assert cli.main(["does_not_exist.wav"]) == 1
    assert "not found" in capsys.readouterr().err


def test_wav_file_stream_simulation(make_wav):
    path = make_wav("a.wav", AUDIO)
    res = translate_stream(iter_wav_chunks(path, 30), CFG, fake_recognizer(["a", "b"])[0],
                           fake_translator()[0], classifier=EnergyClassifier())
    assert res.count(OK) == 2


# --- measurement metadata: SegmentResult fields and the release log ---
def test_segment_result_new_fields_have_defaults_and_old_positional_use_works():
    from gamelingua.integration.stream import SegmentResult
    s = SegmentResult(1.0, 2.0, "ok", "src", "dst")
    assert (s.start_time, s.end_time, s.status) == (1.0, 2.0, "ok")
    assert s.forced_split is False
    assert s.speech_end_time is None and s.release_stream_time is None
    assert s.emitted_at is None and s.ready_at is None


def test_segment_result_carries_vad_metadata_and_timestamps():
    res = run(["a b", "c d"], keep_release_log=True)
    assert len(res.segments) == 2
    for s in res.segments:
        assert s.speech_end_time is not None and s.release_stream_time is not None
        assert s.release_stream_time >= s.speech_end_time - 1e-9
        assert s.emitted_at is not None and s.ready_at is not None
        assert s.ready_at >= s.emitted_at
        assert s.ready_at - s.emitted_at == pytest.approx(s.total_seconds, abs=1e-3)


def test_forced_split_flag_reaches_segment_result_and_release_log():
    cfg = Config(max_speech_seconds=1.0, vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=0)
    res = run(["x y"] * 8, audio=make_audio([(3.2, True), (1, False)]), config=cfg,
              keep_release_log=True)
    assert any(s.forced_split for s in res.segments)
    assert not res.segments[-1].forced_split           # the last piece ends by silence
    forced_by_start = {r["start_time"]: r["forced_split"] for r in res.releases}
    assert [s.forced_split for s in res.segments] == [forced_by_start[s.start_time] for s in res.segments]


def test_release_log_is_off_by_default():
    assert run(["a b", "c d"]).releases is None


def test_release_log_has_metadata_only_for_every_release():
    res = run(["first line", "second line"], keep_release_log=True)
    keys = {"start_time", "end_time", "speech_end_time", "release_stream_time",
            "forced_split", "emitted_at"}
    assert len(res.releases) == 2
    for r in res.releases:
        assert set(r) == keys                           # no audio, no text
    by_start = {s.start_time: s for s in res.segments}
    for r in res.releases:
        s = by_start[r["start_time"]]
        assert r["emitted_at"] == s.emitted_at and r["end_time"] == s.end_time
        assert r["speech_end_time"] == s.speech_end_time
        assert r["release_stream_time"] == s.release_stream_time


def test_release_log_accounts_for_dropped_utterances():
    many = make_audio([(0.5, True), (0.7, False)] * 6)
    cfg = Config(vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=96,
                 speech_queue_size=1, text_queue_size=100)
    res = translate_stream(chunks(many), cfg, fake_recognizer(["x y"] * 6, cfg, delay=0.3)[0],
                           fake_translator(config=cfg)[0], classifier=EnergyClassifier(),
                           keep_release_log=True)
    assert res.speech_dropped >= 1 and not res.timed_out
    assert len(res.releases) == res.stats.utterances == 6
    assert len(res.releases) == (len(res.segments) + res.speech_dropped + res.text_dropped
                                 + res.unfinished)
    done = {s.start_time for s in res.segments}
    lost = [r for r in res.releases if r["start_time"] not in done]
    assert len(lost) == res.speech_dropped + res.text_dropped + res.unfinished >= 1
