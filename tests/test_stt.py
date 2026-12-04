"""STT tests. Mock tests use a fake model (no AI model needed). Real-model tests are in
test_stt_real.py."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from gamelingua.config import FALLBACK_TEMPERATURES, VALORANT_PROMPT, Config, load_config
from gamelingua.stt import cli
from gamelingua.stt.recognizer import (AudioFileError, ModelLoadError, Recognizer,
                                       TranscriptionError)


def fake_model(texts=("Hello", " world "), duration=2.5):
    model = MagicMock()
    segments = [SimpleNamespace(text=t) for t in texts]
    model.transcribe.return_value = (iter(segments), SimpleNamespace(duration=duration))
    return model


@pytest.fixture
def wav(tmp_path):
    p = tmp_path / "a.wav"
    p.write_bytes(b"not a real wav")  # the fake model never reads it
    return p


def test_default_stt_config_is_cpu_int8_base_en():
    c = load_config()
    assert (c.stt_model, c.stt_device, c.stt_compute_type) == ("base.en", "cpu", "int8")


def test_stt_model_is_configurable(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"stt_model": "small.en"}', encoding="utf-8")
    assert load_config(p).stt_model == "small.en"


def test_empty_model_name_is_rejected(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"stt_model": " "}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)


def test_model_is_created_lazily_with_config_values():
    factory = MagicMock(return_value=fake_model())
    rec = Recognizer(Config(stt_model="tiny.en"), model_factory=factory)
    factory.assert_not_called()  # nothing loaded in the constructor
    rec.load_model()
    factory.assert_called_once()
    assert factory.call_args.args[0].stt_model == "tiny.en"


def test_model_is_reused_across_calls(wav):
    model = fake_model()
    factory = MagicMock(return_value=model)
    rec = Recognizer(Config(), model_factory=factory)
    for _ in range(3):
        model.transcribe.return_value = (iter([SimpleNamespace(text="x")]), SimpleNamespace(duration=1))
        rec.transcribe_file(wav)
    assert factory.call_count == 1
    assert model.transcribe.call_count == 3


def test_transcribe_joins_and_strips_segments(wav):
    rec = Recognizer(Config(), model_factory=lambda c: fake_model())
    r = rec.transcribe_file(wav)
    assert r.text == "Hello world"
    assert r.language == "en"
    assert r.audio_seconds == 2.5
    assert r.elapsed_seconds >= 0


def test_transcribe_passes_english_and_beam_size(wav):
    model = fake_model()
    Recognizer(Config(stt_beam_size=3), model_factory=lambda c: model).transcribe_file(wav)
    kwargs = model.transcribe.call_args.kwargs
    assert kwargs["language"] == "en" and kwargs["beam_size"] == 3


def test_empty_result_is_empty_string(wav):
    rec = Recognizer(Config(), model_factory=lambda c: fake_model(texts=()))
    assert rec.transcribe_file(wav).text == ""


def test_inference_time_is_logged_without_text(wav, caplog):
    rec = Recognizer(Config(), model_factory=lambda c: fake_model(texts=("secret words",)))
    with caplog.at_level("INFO"):
        rec.transcribe_file(wav)
    assert "inference=" in caplog.text
    assert "secret words" not in caplog.text  # privacy: raw speech text is not logged


def test_missing_file_raises_and_does_not_load_model(tmp_path):
    factory = MagicMock()
    rec = Recognizer(Config(), model_factory=factory)
    with pytest.raises(AudioFileError):
        rec.transcribe_file(tmp_path / "missing.wav")
    factory.assert_not_called()


def test_directory_path_is_rejected(tmp_path):
    with pytest.raises(AudioFileError):
        Recognizer(Config(), model_factory=MagicMock()).transcribe_file(tmp_path)


def test_model_load_failure_is_wrapped(wav):
    def broken(config):
        raise OSError("no such model")

    with pytest.raises(ModelLoadError):
        Recognizer(Config(), model_factory=broken).transcribe_file(wav)


def test_model_load_is_retried_after_failure(wav):
    calls = []

    def flaky(config):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("temporary")
        return fake_model()

    rec = Recognizer(Config(), model_factory=flaky)
    with pytest.raises(ModelLoadError):
        rec.transcribe_file(wav)
    assert rec.transcribe_file(wav).text == "Hello world"


def test_inference_failure_is_wrapped(wav):
    model = MagicMock()
    model.transcribe.side_effect = RuntimeError("decode error")
    with pytest.raises(TranscriptionError):
        Recognizer(Config(), model_factory=lambda c: model).transcribe_file(wav)


def test_failure_while_reading_segments_is_wrapped(wav):
    def bad_segments():
        yield SimpleNamespace(text="ok")
        raise RuntimeError("broken audio")

    model = MagicMock()
    model.transcribe.return_value = (bad_segments(), SimpleNamespace(duration=1))
    with pytest.raises(TranscriptionError):
        Recognizer(Config(), model_factory=lambda c: model).transcribe_file(wav)


def test_cli_missing_file_returns_1(tmp_path, capsys):
    cfg = tmp_path / "c.json"
    cfg.write_text(f'{{"log_dir": "{(tmp_path / "logs").as_posix()}"}}', encoding="utf-8")
    assert cli.main([str(tmp_path / "none.wav"), "--config", str(cfg)]) == 1
    assert "not found" in capsys.readouterr().err


def test_cli_bad_config_returns_2(tmp_path, capsys):
    assert cli.main(["x.wav", "--config", str(tmp_path / "none.json")]) == 2


def test_cli_prints_text(tmp_path, monkeypatch, capsys):
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"x")
    cfg = tmp_path / "c.json"
    cfg.write_text(f'{{"log_dir": "{(tmp_path / "logs").as_posix()}"}}', encoding="utf-8")
    monkeypatch.setattr(cli, "Recognizer",
                        lambda config: Recognizer(config, model_factory=lambda c: fake_model()))
    assert cli.main([str(wav), "--config", str(cfg), "--model", "tiny.en"]) == 0
    assert capsys.readouterr().out.strip() == "Hello world"


def transcribe_kwargs(config, wav):
    model = fake_model()
    Recognizer(config, model_factory=lambda c: model).transcribe_file(wav)
    return model.transcribe.call_args.kwargs


def test_default_decoding_keeps_fallback_and_no_prompt(wav):
    kwargs = transcribe_kwargs(load_config(), wav)
    assert kwargs["temperature"] == list(FALLBACK_TEMPERATURES) and kwargs["beam_size"] == 1
    assert "initial_prompt" not in kwargs


def test_temperature_zero_is_opt_in(tmp_path, wav):
    p = tmp_path / "c.json"
    p.write_text('{"stt_temperature": [0.0]}', encoding="utf-8")
    assert transcribe_kwargs(load_config(p), wav)["temperature"] == [0.0]


def test_temperature_fallback_can_be_restored_from_json(tmp_path, wav):
    p = tmp_path / "c.json"
    p.write_text('{"stt_temperature": [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]}', encoding="utf-8")
    config = load_config(p)
    assert config.stt_temperature == FALLBACK_TEMPERATURES
    assert transcribe_kwargs(config, wav)["temperature"] == list(FALLBACK_TEMPERATURES)


def test_valorant_prompt_is_passed_only_when_enabled(tmp_path, wav):
    p = tmp_path / "c.json"
    p.write_text('{"stt_use_initial_prompt": true}', encoding="utf-8")
    assert transcribe_kwargs(load_config(p), wav)["initial_prompt"] == VALORANT_PROMPT
    off = Config(stt_use_initial_prompt=False, stt_initial_prompt="custom words")
    assert "initial_prompt" not in transcribe_kwargs(off, wav)


def test_custom_prompt_replaces_the_default(wav):
    config = Config(stt_use_initial_prompt=True, stt_initial_prompt="custom words")
    assert transcribe_kwargs(config, wav)["initial_prompt"] == "custom words"


@pytest.mark.parametrize("bad", [
    '{"stt_temperature": []}', '{"stt_temperature": 0}', '{"stt_temperature": [1.5]}',
    '{"stt_temperature": [-0.1]}', '{"stt_temperature": ["0"]}', '{"stt_temperature": [true]}',
    '{"stt_use_initial_prompt": "false"}', '{"stt_initial_prompt": null}',
    '{"stt_use_initial_prompt": true, "stt_initial_prompt": " "}'])
def test_invalid_decoding_settings_are_rejected(tmp_path, bad):
    p = tmp_path / "c.json"
    p.write_text(bad, encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)
