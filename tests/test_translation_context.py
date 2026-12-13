"""Context-aware glossary and post-processing tests (no model needed)."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from gamelingua.config import Config, validate_config
from gamelingua.translation.backends import NllbBackend
from gamelingua.translation.glossary import fix_particles, has_game_signal, preprocess
from gamelingua.translation.postprocess import collapse_repeats, postprocess
from gamelingua.translation.translator import Translator


# ---- pre-processing: only game sentences are rewritten -------------------------------------
@pytest.mark.parametrize("text", [
    "The spike in the graph looks strange.",
    "The spike in sales surprised everyone.",
    "Is this site safe for kids?",
    "The mid-season sale starts on Friday.",
    "My ultimate goal is to become a doctor.",
    "I need to peek at the cake in the oven.",
    "He's low on money.", "Save the next round of funding.", "We lost comms with the ship.",
    "The enemy plant is hiding a spike in the garden.", "The enemy took a peek at the gift.",
    "We should rotate the tires every six months.",
    "He didn't plant any trees last year.",
])
def test_general_sentences_are_not_touched(text):
    assert preprocess(text).text == text and not preprocess(text).tags


@pytest.mark.parametrize("text, expected", [
    ("The spike is down.", "The bomb has been dropped."),   # no "The the"
    ("Spike down.", "The bomb has been dropped."),
    ("My ult's ready.", "My ultimate ability's ready."),
    ("Our comms are bad, enemies are close.", "Our voice chat are bad, enemies are close."),
    ("One shot, he's low.", "One shot, he has little health left."),
    ("Save this round, enemies have rifles.", "Skip buying this round, enemies have rifles."),
    ("Don't peek heaven, Jett is there.", "Don't look at the upper floor, 제트 is there."),
])
def test_game_sentences_are_rewritten(text, expected):
    assert preprocess(text).text == expected


@pytest.mark.parametrize("text", [
    "Plant the spike.", "Plant the spike on the roof to hold the vine.", "We plant a spike of lavender near the fence.",
    "I plant flowers in the garden every spring.",
])
def test_plant_alone_is_not_a_game_signal(text):
    assert not has_game_signal(text) and preprocess(text).text == text


def test_plant_with_a_site_is_still_a_game_sentence():
    assert preprocess("Plant the spike at B site.").text == "Plant the bomb at area B."


@pytest.mark.parametrize("text, kept", [
    ("Three enemies at C long.", ["C", "three"]),
    ("Don't rush B, they have two on site.", ["B", "don't", "two"]),
    ("We can't rotate to A, they have two there.", ["A", "can't", "two"]),
    ("Nobody is on B site.", ["B"]),
])
def test_rewrite_keeps_numbers_letters_and_negations(text, kept):
    out = preprocess(text).text
    for token in kept:
        assert token.lower() in out.lower().replace("’", "'") or token in out


def test_rewrite_that_loses_a_negation_is_rejected(monkeypatch):
    import gamelingua.translation.glossary as g
    monkeypatch.setattr(g, "_RULES", [("x", g.re.compile(r"Don't "), "", False)])
    assert preprocess("Don't peek mid.").text == "Don't peek mid."  # falls back to the original


def test_game_mode_off_changes_nothing():
    assert preprocess("Plant the spike.", game_mode=False).text == "Plant the spike."


def test_spike_tag_not_set_when_source_already_says_bomb():
    assert "spike" not in preprocess("Plant the bomb, spike down.").tags


# ---- post-processing -------------------------------------------------------------------------
def test_term_fix_only_when_rule_fired():
    assert postprocess("폭탄이 터졌다", "The bomb exploded.", set()) == "폭탄이 터졌다"
    assert postprocess("폭탄이 떨어졌어", "The spike is down.", {"spike"}) == "스파이크가 떨어졌어"


@pytest.mark.parametrize("term, text, expected", [
    ("스파이크", "스파이크이 떨어졌어", "스파이크가 떨어졌어"),
    ("궁극기", "궁극기은 준비됐어", "궁극기는 준비됐어"),
    ("궁극기", "궁극기를 써", "궁극기를 써"),
    ("스파이크", "스파이크를 설치해", "스파이크를 설치해"),
])
def test_particles_follow_the_last_syllable(term, text, expected):
    assert fix_particles(text, term) == expected


def test_ult_translation_is_mapped_to_game_term():
    assert postprocess("내 최고의 능력은 준비됐어", "My ult's ready.", {"ult"}) == "내 궁극기는 준비됐어"


def test_repeats_collapsed_when_source_does_not_repeat():
    assert postprocess("가 가 가 가 가", "Please move.", set()) == "가"
    assert collapse_repeats("A로 가자. A로 가자.") == "A로 가자."
    assert collapse_repeats("두 명이 A에 있어. 한 명이 B에 있어.") == "두 명이 A에 있어. 한 명이 B에 있어."


def test_runaway_repeat_is_capped_when_source_repeats():
    out = postprocess(" ".join(["가"] * 24), "Go go go go go go.", set())
    assert out.split() == ["가"] * 7
    assert postprocess("가 가", "Go go.", set()) == "가 가"  # faithful repetition stays


def test_filler_is_not_translated_literally():
    assert postprocess("글래스 글래스", "Blah blah.", set()) == "어쩌고저쩌고"


def test_casual_endings_only_for_short_game_callouts():
    assert postprocess("B 구역으로 이동하세요.", "Rotate to B site.", set()) == "B 구역으로 이동해."
    assert postprocess("A에 두 명이 있습니다.", "Two enemies at A.", set()) == "A에 두 명이 있어."
    assert postprocess("낮습니다.", "Two enemies at A.", set()) == "낮습니다."   # adjective: untouched
    assert postprocess("소금을 주세요.", "Please pass the salt.", set()) == "소금을 주세요."
    assert postprocess("정말 고마워요", "Thank you so much.", set()) == "정말 고마워요"
    long = "A 구역으로 이동하세요."
    src = "Rotate to B site and then peek mid with the team when they push now."  # > 8 words
    assert postprocess(long, src, set()) == long
    assert postprocess("B 구역으로 이동하세요.", "Rotate to B site.", set(), game_mode=False) == "B 구역으로 이동하세요."


# ---- translator / config / backend wiring -----------------------------------------------------
def _translator(config):
    backend = MagicMock()
    backend.translate.return_value = "폭탄이 떨어졌어요"
    return Translator(config, backend_factory=MagicMock(return_value=backend)), backend


def test_translator_applies_pre_and_post_processing():
    translator, backend = _translator(Config())
    result = translator.translate("The spike is down.")
    backend.translate.assert_called_once_with("The bomb has been dropped.")
    assert result.text == "스파이크가 떨어졌어요"


def test_game_mode_off_sends_text_unchanged():
    translator, backend = _translator(replace(Config(), translation_game_mode=False))
    translator.translate("The spike is down.")
    backend.translate.assert_called_once_with("The spike is down.")


def test_glossary_off_disables_everything():
    translator, backend = _translator(replace(Config(), translation_use_glossary=False))
    assert translator.translate("The spike is down.").text == "폭탄이 떨어졌어요"
    backend.translate.assert_called_once_with("The spike is down.")


def test_defaults_keep_beam_4_and_repetition_options_off():
    c = Config()
    assert (c.translation_beam_size, c.translation_repetition_penalty, c.translation_no_repeat_ngram_size) == (4, 1.0, 0)
    assert c.translation_game_mode is True


@pytest.mark.parametrize("field, value", [("translation_repetition_penalty", 0.9),
                                          ("translation_no_repeat_ngram_size", -1),
                                          ("translation_game_mode", "yes")])
def test_config_rejects_bad_new_values(field, value):
    with pytest.raises(ValueError, match=field):
        validate_config(replace(Config(), **{field: value}))


@pytest.mark.parametrize("config_kwargs, expected", [
    ({}, {}),
    ({"translation_repetition_penalty": 1.2, "translation_no_repeat_ngram_size": 3},
     {"repetition_penalty": 1.2, "no_repeat_ngram_size": 3}),
])
def test_backend_passes_repetition_options_only_when_enabled(tmp_path, monkeypatch, config_kwargs, expected):
    for name in ("model.bin", "tokenizer.json"):
        (tmp_path / name).write_bytes(b"")
    tokenizer = MagicMock()
    tokenizer.encode.return_value = SimpleNamespace(tokens=["hi"])
    tokenizer.decode.return_value = "안녕"
    engine = MagicMock()
    engine.translate_batch.return_value = [SimpleNamespace(hypotheses=[["kor_Hang", "x"]])]
    monkeypatch.setattr("ctranslate2.Translator", MagicMock(return_value=engine))
    monkeypatch.setattr("tokenizers.Tokenizer", MagicMock(from_file=MagicMock(return_value=tokenizer)))
    NllbBackend(replace(Config(), translation_model_dir=str(tmp_path), **config_kwargs)).translate("hi")
    kwargs = engine.translate_batch.call_args.kwargs
    assert kwargs["beam_size"] == 4
    assert {k: kwargs[k] for k in ("repetition_penalty", "no_repeat_ngram_size") if k in kwargs} == expected


@pytest.mark.parametrize("text, expected", [
    ("Save next round, enemies have rifles.", "Skip buying next round, enemies have rifles."),
    ("Save this round, enemies have rifles.", "Skip buying this round, enemies have rifles."),
    ("Save the next round, enemies have rifles.", "Skip buying the next round, enemies have rifles."),
])
def test_save_round_keeps_the_time_word(text, expected):
    assert preprocess(text).text == expected


def test_rewrite_that_loses_a_time_word_is_rejected(monkeypatch):
    import gamelingua.translation.glossary as g
    monkeypatch.setattr(g, "_RULES", [("x", g.re.compile(r"next "), "", False)])
    assert preprocess("Peek next round.").text == "Peek next round."


def test_agent_names_can_be_left_alone_for_models_that_drop_them():
    assert preprocess("Raze is flanking through hell.", protect_names=False).text == "Raze is flanking through hell."
    assert preprocess("Raze is flanking through hell.").text.startswith("레이즈")


def test_comma_list_is_not_collapsed_but_space_repeats_are():
    text = "A에서 한 적, A에서 한 적, A에서 한 적."
    assert postprocess(text, "One enemy at A, one enemy at A short, one enemy at A main.", set()) == text
    assert postprocess("가자 가자 가자 가자", "Please move out.", set()) == "가자"


def test_source_that_repeats_a_clause_is_not_deduplicated():
    src = "One shot. One shot. He is low."
    out = "한 발. 한 발. 체력이 없어."
    assert postprocess(out, src, set()) == out
