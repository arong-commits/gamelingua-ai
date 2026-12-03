"""REAL VAD + faster-whisper + NLLB integration test on a WAV file (slow).

Environment variables (both required, otherwise skipped):
  GAMELINGUA_TEST_WAV       English speech WAV
  GAMELINGUA_TEST_MT_MODEL  translation model folder
Optional: GAMELINGUA_MODEL_DIR (Whisper model cache folder). Run: pytest -m slow -s
Translation QUALITY and STT accuracy are not checked; a person has to read the printed result.
"""
import os
import re
from dataclasses import replace

import pytest

from gamelingua.audio.preprocess import iter_wav_chunks
from gamelingua.config import Config
from gamelingua.integration.stream import OK, translate_stream
from gamelingua.stt.recognizer import Recognizer
from gamelingua.translation.translator import Translator

WAV = os.environ.get("GAMELINGUA_TEST_WAV")
MT_MODEL = os.environ.get("GAMELINGUA_TEST_MT_MODEL")

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not (WAV and os.path.isfile(WAV) and MT_MODEL),
                       reason="set GAMELINGUA_TEST_WAV and GAMELINGUA_TEST_MT_MODEL"),
]


def test_real_wav_is_translated_to_korean_and_models_are_reused():
    config = replace(Config(), translation_model_dir=MT_MODEL,
                     speech_queue_size=10_000, text_queue_size=10_000)
    if "GAMELINGUA_MODEL_DIR" in os.environ:
        config = replace(config, stt_model_dir=os.environ["GAMELINGUA_MODEL_DIR"])
    recognizer, translator = Recognizer(config), Translator(config)
    models = recognizer.load_model(), translator.load_model()

    for run in (1, 2):  # second run reuses the same loaded models
        result = translate_stream(iter_wav_chunks(WAV, config.chunk_ms), config,
                                  recognizer, translator)
        assert not result.timed_out and result.segments
        for s in result.segments:
            print(f"\nrun {run} [{s.start_time:.2f}-{s.end_time:.2f}s] {s.source_text} -> "
                  f"{s.translated_text} (stt {s.stt_seconds:.2f}s, mt {s.translation_seconds:.2f}s, "
                  f"total {s.total_seconds:.2f}s)")
            assert s.status == OK and re.search("[가-힣]", s.translated_text)
        print(f"run {run} whole stream: {result.elapsed_seconds:.2f}s")
        assert (recognizer.load_model(), translator.load_model()) == models
