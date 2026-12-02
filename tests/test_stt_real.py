"""REAL faster-whisper inference test (slow, needs the model + a test WAV).

Skipped unless these environment variables are set:
  GAMELINGUA_TEST_WAV    path to an English speech WAV (public domain / own recording)
  GAMELINGUA_TEST_WORDS  comma-separated words that must appear in the result
Optional: GAMELINGUA_MODEL_DIR (model cache folder). Run: pytest -m slow
"""
import os

import pytest

from gamelingua.config import Config
from gamelingua.stt.recognizer import Recognizer

WAV = os.environ.get("GAMELINGUA_TEST_WAV")
pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not WAV or not os.path.isfile(WAV or ""),
                       reason="set GAMELINGUA_TEST_WAV to run real-model tests"),
]


def test_real_model_transcribes_english_wav():
    kwargs = {"stt_model_dir": os.environ["GAMELINGUA_MODEL_DIR"]} if "GAMELINGUA_MODEL_DIR" in os.environ else {}
    rec = Recognizer(Config(**kwargs))
    result = rec.transcribe_file(WAV)
    assert result.text, "empty transcription"
    words = [w.strip().lower() for w in os.environ.get("GAMELINGUA_TEST_WORDS", "").split(",") if w.strip()]
    for w in words:
        assert w in result.text.lower(), f"'{w}' not in: {result.text}"
    assert rec.load_model() is rec.load_model()  # model object is reused
