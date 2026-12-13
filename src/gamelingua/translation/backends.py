"""Model-specific translation backends.

A backend loads its model in __init__(config) and implements translate(text) -> str.
To support another model, write one class and add it to BACKENDS.
"""
from pathlib import Path
from typing import Protocol

from gamelingua.config import Config


class TranslationBackend(Protocol):
    def translate(self, text: str) -> str:
        """Translate one English text to Korean."""


class NllbBackend:
    """NLLB-200 converted to CTranslate2. License: CC-BY-NC-4.0 (NON-COMMERCIAL use only)."""

    # NLLB uses its own language codes.
    SOURCE_LANG = "eng_Latn"
    TARGET_LANG = "kor_Hang"

    def __init__(self, config: Config):
        model_dir = Path(config.translation_model_dir)
        for name in ("model.bin", "tokenizer.json"):
            if not (model_dir / name).is_file():
                raise FileNotFoundError(f"model file not found: {model_dir / name}")
        # Both packages are installed together with faster-whisper.
        import ctranslate2
        from tokenizers import Tokenizer

        self._tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._translator = ctranslate2.Translator(
            str(model_dir),
            device="cpu",
            compute_type=config.translation_compute_type,
            inter_threads=1,  # one sentence at a time
            intra_threads=config.translation_cpu_threads,  # CPU threads used for that sentence
        )
        self._beam_size = config.translation_beam_size
        # Optional repetition guards; only passed to the engine when switched on.
        self._extra = {}
        if config.translation_repetition_penalty > 1.0:
            self._extra["repetition_penalty"] = config.translation_repetition_penalty
        if config.translation_no_repeat_ngram_size > 0:
            self._extra["no_repeat_ngram_size"] = config.translation_no_repeat_ngram_size

    def translate(self, text: str) -> str:
        tokens = self._tokenizer.encode(text, add_special_tokens=False).tokens
        # NLLB input format: source language code + tokens + end-of-sentence.
        source = [self.SOURCE_LANG, *tokens, "</s>"]
        result = self._translator.translate_batch(
            [source],
            target_prefix=[[self.TARGET_LANG]],  # forces Korean output
            beam_size=self._beam_size,
            max_decoding_length=256,
            **self._extra,
        )
        output = result[0].hypotheses[0]
        if output and output[0] == self.TARGET_LANG:
            output = output[1:]
        return self._tokenizer.decode([self._tokenizer.token_to_id(t) for t in output]).strip()


BACKENDS = {"nllb": NllbBackend}


def create_backend(config: Config) -> TranslationBackend:
    try:
        backend_class = BACKENDS[config.translation_backend]
    except KeyError:
        raise ValueError(f"unknown translation backend '{config.translation_backend}' "
                         f"(available: {sorted(BACKENDS)})") from None
    return backend_class(config)
