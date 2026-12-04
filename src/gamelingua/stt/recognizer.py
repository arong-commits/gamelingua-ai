"""Speech-to-text with faster-whisper (English only in the MVP).

The model is loaded ONCE (lazily, on first use) and reused, because loading takes seconds.
"""
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from gamelingua.config import Config

logger = logging.getLogger(__name__)


class SttError(Exception):
    """Base class for all STT errors."""


class AudioFileError(SttError):
    """The input audio file is missing or not a file."""


class ModelLoadError(SttError):
    """The Whisper model could not be loaded."""


class TranscriptionError(SttError):
    """Inference failed."""


@dataclass
class TranscriptionResult:
    text: str
    language: str
    audio_seconds: float
    elapsed_seconds: float  # inference time (model loading is not included)


def _default_model_factory(config: Config):
    # Imported here so the rest of the app (and the unit tests) work without the heavy package.
    from faster_whisper import WhisperModel

    return WhisperModel(
        config.stt_model,
        device=config.stt_device,
        compute_type=config.stt_compute_type,
        download_root=config.stt_model_dir,
    )


def transcribe_options(config: Config) -> dict:
    """Keyword arguments for WhisperModel.transcribe() that come from the settings."""
    options = {"language": config.source_language, "beam_size": config.stt_beam_size,
               "temperature": list(config.stt_temperature)}
    if config.stt_use_initial_prompt:
        options["initial_prompt"] = config.stt_initial_prompt
    return options


class Recognizer:
    def __init__(self, config: Config, model_factory=None):
        """`model_factory(config)` builds the model. Tests pass a fake one (Mock)."""
        self.config = config
        self._model_factory = model_factory or _default_model_factory
        self._model = None

    def load_model(self):
        """Load the model once; later calls return the same object."""
        if self._model is None:
            logger.info("loading STT model '%s' (device=%s, compute_type=%s)",
                        self.config.stt_model, self.config.stt_device,
                        self.config.stt_compute_type)
            start = time.perf_counter()
            try:
                self._model = self._model_factory(self.config)
            except Exception as e:
                raise ModelLoadError(f"failed to load model '{self.config.stt_model}': {e}") from e
            logger.info("STT model loaded in %.2fs", time.perf_counter() - start)
        return self._model

    def transcribe_file(self, wav_path) -> TranscriptionResult:
        """Transcribe an audio file (WAV) to English text."""
        path = Path(wav_path)
        if not path.is_file():
            raise AudioFileError(f"audio file not found: {path}")
        return self._transcribe(str(path), path.name)

    def transcribe_audio(self, audio, label: str = "audio") -> TranscriptionResult:
        """Transcribe a float32 mono 16kHz numpy array (e.g. one utterance from the VAD)."""
        return self._transcribe(audio, label)

    def _transcribe(self, model_input, label: str) -> TranscriptionResult:
        model = self.load_model()
        start = time.perf_counter()
        try:
            segments, info = model.transcribe(model_input, **transcribe_options(self.config))
            # `segments` is a lazy generator: inference actually runs while we iterate.
            text = " ".join(seg.text.strip() for seg in segments).strip()
        except Exception as e:
            raise TranscriptionError(f"transcription failed for {label}: {e}") from e
        elapsed = time.perf_counter() - start
        duration = float(getattr(info, "duration", 0.0))
        logger.info("transcribed %s: audio=%.2fs, inference=%.2fs, chars=%d",
                    label, duration, elapsed, len(text))  # text itself is not logged (privacy)
        return TranscriptionResult(text=text, language=self.config.source_language,
                                   audio_seconds=duration, elapsed_seconds=elapsed)
