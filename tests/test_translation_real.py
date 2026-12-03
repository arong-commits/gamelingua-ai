"""Real NLLB model tests. Skipped unless GAMELINGUA_TEST_MT_MODEL points to the model folder.

These check that Korean text comes out; translation QUALITY must be judged by a person
(run with -s to see the sentences).
"""
import os
import re
from dataclasses import replace

import pytest

from gamelingua.config import Config
from gamelingua.translation.translator import Translator

MODEL_DIR = os.environ.get("GAMELINGUA_TEST_MT_MODEL")

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not MODEL_DIR, reason="GAMELINGUA_TEST_MT_MODEL is not set"),
]

SENTENCES = [
    "Two enemies at A main.", "Rotate to B site.", "Spike down.", "One enemy behind you.",
    "Save your weapon.", "Don't peek mid.", "Jett is holding heaven.", "I'm low HP.",
    "Plant the spike.", "Let's rush B.",
]


@pytest.fixture(scope="module")
def translator():
    return Translator(replace(Config(), translation_model_dir=MODEL_DIR))


@pytest.mark.parametrize("sentence", SENTENCES)
def test_real_translation_is_korean(translator, sentence):
    result = translator.translate(sentence)
    print(f"\n{sentence} -> {result.text}")
    assert re.search("[가-힣]", result.text)


def test_real_model_is_reused(translator):
    assert translator.load_model() is translator.load_model()
