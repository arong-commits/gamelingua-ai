"""Translation unit tests. All models here are Mocks; see test_translation_real.py."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from gamelingua.config import Config, validate_config
from gamelingua.translation import cli
from gamelingua.translation.backends import NllbBackend, create_backend
from gamelingua.translation.errors import InferenceError, InvalidInputError, ModelLoadError
from gamelingua.translation.glossary import apply_glossary
from gamelingua.translation.translator import Translator


def make_translator(config=None, output="번역"):
    backend = MagicMock()
    backend.translate.return_value = output
    factory = MagicMock(return_value=backend)
    return Translator(config or Config(), backend_factory=factory), backend, factory


def test_translate_returns_result():
    translator, _, _ = make_translator()
    result = translator.translate("  Hello\n  there. ")
    assert (result.source_text, result.text) == ("Hello there.", "번역")
    assert result.elapsed_seconds >= 0


def test_model_is_loaded_once_and_reused():
    translator, _, factory = make_translator()
    assert factory.call_count == 0  # lazy
    translator.translate("one")
    translator.translate("two")
    assert factory.call_count == 1


@pytest.mark.parametrize("bad", ["", "   \n", None, 123, b"hello", "123 !!!", "안녕", "a" * 501])
def test_invalid_input_is_rejected_without_loading_model(bad):
    translator, _, factory = make_translator()
    with pytest.raises(InvalidInputError):
        translator.translate(bad)
    assert factory.call_count == 0


def test_load_failure_is_wrapped_and_retried():
    factory = MagicMock(side_effect=[RuntimeError("broken"), MagicMock()])
    translator = Translator(Config(), backend_factory=factory)
    with pytest.raises(ModelLoadError, match="broken"):
        translator.load_model()
    translator.load_model()
    assert factory.call_count == 2


def test_inference_failure_is_wrapped():
    translator, backend, _ = make_translator()
    backend.translate.side_effect = RuntimeError("boom")
    with pytest.raises(InferenceError, match="boom"):
        translator.translate("hello")


def test_missing_model_folder_raises_model_load_error(tmp_path):
    config = replace(Config(), translation_model_dir=str(tmp_path / "nothing"))
    with pytest.raises(ModelLoadError, match="model file not found"):
        Translator(config).translate("hello")


def test_unknown_backend():
    with pytest.raises(ValueError, match="unknown translation backend"):
        create_backend(replace(Config(), translation_backend="nope"))


def test_nllb_backend_token_format_and_threads(tmp_path, monkeypatch):
    for name in ("model.bin", "tokenizer.json"):
        (tmp_path / name).write_bytes(b"")
    tokenizer = MagicMock()
    tokenizer.encode.return_value = SimpleNamespace(tokens=["hi"])
    tokenizer.token_to_id.return_value = 7
    tokenizer.decode.return_value = " 안녕 "
    engine = MagicMock()
    engine.translate_batch.return_value = [SimpleNamespace(hypotheses=[["kor_Hang", "x"]])]
    engine_class = MagicMock(return_value=engine)
    monkeypatch.setattr("ctranslate2.Translator", engine_class)
    monkeypatch.setattr("tokenizers.Tokenizer", MagicMock(from_file=MagicMock(return_value=tokenizer)))

    config = replace(Config(), translation_model_dir=str(tmp_path), translation_cpu_threads=2)
    assert NllbBackend(config).translate("hi") == "안녕"
    assert engine_class.call_args.kwargs["intra_threads"] == 2
    assert engine_class.call_args.kwargs["compute_type"] == "int8"
    assert engine.translate_batch.call_args.args[0] == [["eng_Latn", "hi", "</s>"]]
    assert engine.translate_batch.call_args.kwargs["target_prefix"] == [["kor_Hang"]]
    tokenizer.token_to_id.assert_called_once_with("x")  # language code removed


@pytest.mark.parametrize("text, expected", [
    ("Spike down.", "The bomb has been dropped."),
    ("Plant the spike at B site.", "Plant the bomb at area B."),
    ("Rotate to B site.", "Move to area B."),
    ("Save your weapon.", "Keep your gun."),
    ("Don't peek mid.", "Don't look at the middle."),
    ("Jett is holding heaven.", "제트 is holding the upper floor."),
    ("Let's rush B.", "Let's attack B quickly."),
])
def test_glossary_rewrites_jargon(text, expected):
    assert apply_glossary(text) == expected


@pytest.mark.parametrize("text", [
    "Don't rush a decision.", "This is a site for games.", "See you in the mid-season.",
    "two enemies at A main", "I'm low HP.", "Plant the spike.",
])
def test_glossary_leaves_other_text_alone(text):
    assert apply_glossary(text) == text


@pytest.mark.parametrize("enabled, sent", [(True, "Plant the bomb at area B."), (False, "Plant the spike at B site.")])
def test_glossary_can_be_disabled(enabled, sent):
    translator, backend, _ = make_translator(replace(Config(), translation_use_glossary=enabled))
    translator.translate("Plant the spike at B site.")
    backend.translate.assert_called_once_with(sent)


@pytest.mark.parametrize("field", ["translation_cpu_threads", "translation_beam_size"])
def test_config_rejects_non_positive_values(field):
    with pytest.raises(ValueError, match=field):
        validate_config(replace(Config(), **{field: 0}))


@pytest.fixture
def fake_cli(monkeypatch):
    translator, backend, factory = make_translator(output="스파이크")
    monkeypatch.setattr(cli, "Translator", lambda config: translator)
    monkeypatch.setattr(cli, "setup_logging", lambda *args: None)
    return backend, factory


def test_cli_single_sentence(fake_cli, capsys):
    assert cli.main(["Spike down."]) == 0
    assert capsys.readouterr().out.strip() == "스파이크"


def test_cli_empty_sentence_fails(fake_cli, capsys):
    assert cli.main([""]) == 1
    assert "text is empty" in capsys.readouterr().err


def test_cli_invalid_threads(capsys):
    assert cli.main(["hi", "--threads", "0"]) == 2
    assert "translation_cpu_threads" in capsys.readouterr().err


def test_cli_interactive_continues_after_bad_input(fake_cli, monkeypatch, capsys):
    backend, factory = fake_cli
    lines = iter(["123", "one", "two", ""])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))
    assert cli.main([]) == 0
    assert backend.translate.call_count == 2
    assert factory.call_count == 1
    assert "no English letters" in capsys.readouterr().err
