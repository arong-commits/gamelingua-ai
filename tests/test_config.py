import json

import pytest

from gamelingua.config import Config, load_config


def test_defaults_are_mvp_values():
    c = load_config()
    assert c.sample_rate == 16000
    assert c.max_subtitle_lines == 2
    assert c.subtitle_seconds == 5.0
    assert (c.source_language, c.target_language) == ("en", "ko")


def test_json_overrides_defaults(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"speech_queue_size": 7}), encoding="utf-8")
    c = load_config(p)
    assert c.speech_queue_size == 7
    assert c.audio_queue_size == Config().audio_queue_size  # others keep defaults


def test_unknown_key_is_rejected(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"no_such_option": 1}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)


def test_invalid_value_is_rejected(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"audio_queue_size": 0}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)


def test_vad_defaults():
    c = load_config()
    assert (c.vad_threshold, c.vad_min_silence_ms, c.max_speech_seconds) == (0.5, 500, 10.0)


@pytest.mark.parametrize("bad", ['{"vad_threshold": 1.5}', '{"vad_min_silence_ms": 0}',
                                 '{"vad_block_frames": 0}', '{"vad_pad_ms": -1}'])
def test_invalid_vad_values_are_rejected(tmp_path, bad):
    p = tmp_path / "c.json"
    p.write_text(bad, encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(p)
