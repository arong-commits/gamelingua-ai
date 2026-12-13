"""English -> Korean translation. Independent of the STT module: text in, text out.

The model is loaded ONCE (lazily, on first use) and reused.
"""
import logging
import re
import time
from dataclasses import dataclass

from gamelingua.config import Config
from gamelingua.translation.backends import create_backend
from gamelingua.translation.errors import InferenceError, InvalidInputError, ModelLoadError
from gamelingua.translation.glossary import Prepared, preprocess
from gamelingua.translation.postprocess import postprocess

logger = logging.getLogger(__name__)


@dataclass
class TranslationResult:
    source_text: str
    text: str
    elapsed_seconds: float  # inference time (model loading is not included)


class Translator:
    def __init__(self, config: Config, backend_factory=None):
        """`backend_factory(config)` builds the backend. Tests pass a fake one (Mock)."""
        self.config = config
        self._backend_factory = backend_factory or create_backend
        self._backend = None

    def load_model(self):
        """Load the model once; later calls return the same object."""
        if self._backend is None:
            logger.info("loading translation model '%s' (backend=%s, threads=%d)",
                        self.config.translation_model_dir, self.config.translation_backend,
                        self.config.translation_cpu_threads)
            start = time.perf_counter()
            try:
                self._backend = self._backend_factory(self.config)
            except Exception as e:
                raise ModelLoadError(f"failed to load translation model: {e}") from e
            logger.info("translation model loaded in %.2fs", time.perf_counter() - start)
        return self._backend

    def translate(self, text: str) -> TranslationResult:
        source = self._validate(text)  # checked first, so bad input never loads the model
        backend = self.load_model()
        start = time.perf_counter()
        try:
            use_terms = self.config.translation_use_glossary
            game_mode = self.config.translation_game_mode
            prepared = preprocess(source, game_mode) if use_terms else Prepared(source)
            translated = backend.translate(prepared.text)
            if use_terms:
                translated = postprocess(translated, source, prepared.tags, game_mode)
        except Exception as e:
            raise InferenceError(f"translation failed: {e}") from e
        elapsed = time.perf_counter() - start
        logger.info("translated: input_chars=%d, inference=%.2fs",
                    len(source), elapsed)  # text itself is not logged (privacy)
        return TranslationResult(source_text=source, text=translated, elapsed_seconds=elapsed)

    def _validate(self, text) -> str:
        if not isinstance(text, str):
            raise InvalidInputError(f"text must be a string, got {type(text).__name__}")
        cleaned = " ".join(text.split())  # also removes newlines and tabs
        if not cleaned:
            raise InvalidInputError("text is empty")
        if len(cleaned) > self.config.translation_max_input_chars:
            raise InvalidInputError(
                f"text is too long ({len(cleaned)} > {self.config.translation_max_input_chars} chars)")
        if not re.search("[A-Za-z]", cleaned):
            raise InvalidInputError("text contains no English letters")
        return cleaned
