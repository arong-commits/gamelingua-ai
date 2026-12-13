"""Application settings. Defaults live here; an optional JSON file can override them."""
import json
from dataclasses import dataclass, fields
from pathlib import Path

# faster-whisper's own default: retry with a higher temperature when a result looks bad.
# Optional "stt_temperature": [0.0] in the JSON config turns retries off: bounded latency, but
# repetition hallucinations are no longer rejected.
FALLBACK_TEMPERATURES = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
# Words the decoder is nudged towards when the prompt is enabled (effect on real speech unverified).
VALORANT_PROMPT = ("Valorant voice chat callouts: spike, plant, defuse, rotate, flank, rush, peek, "
                   "A site, B site, A main, mid, heaven, rifle, Vandal, Phantom, Operator, eco, "
                   "round, enemies.")


@dataclass(frozen=True)
class Config:
    # Audio (16kHz mono is the input format of Whisper)
    sample_rate: int = 16000
    chunk_ms: int = 30
    # Queue sizes (maxsize). Small on purpose: old data is dropped, never accumulated.
    audio_queue_size: int = 100
    speech_queue_size: int = 3
    text_queue_size: int = 5
    # VAD (Silero VAD bundled with faster-whisper) and utterance detection
    vad_threshold: float = 0.5        # speech probability >= this -> speech frame
    vad_min_silence_ms: int = 500     # this much silence ends an utterance
    vad_min_speech_ms: int = 250      # shorter sounds (clicks, coughs) are discarded
    vad_pad_ms: int = 200             # audio kept before the start / after the end
    vad_block_frames: int = 4         # frames classified per call (4 x 32ms = 128ms)
    vad_warmup_frames: int = 8        # past frames re-fed to the VAD model as context
    max_speech_seconds: float = 10.0  # longer speech is cut into pieces
    # Subtitles
    subtitle_seconds: float = 5.0
    max_subtitle_lines: int = 2
    # Overlay window (sizes are logical pixels: Windows display scaling is applied on top)
    overlay_screen: int = -1              # monitor index, -1 = primary monitor
    overlay_margin_left: int = 20
    overlay_margin_bottom: int = 120
    overlay_max_width: int = 280
    overlay_max_height: int = 56
    overlay_background_opacity: float = 0.5   # 0 = invisible, 1 = solid black
    overlay_font_size: int = 16
    # Language (MVP: English -> Korean only)
    source_language: str = "en"
    target_language: str = "ko"
    # STT (faster-whisper). CPU + int8 is the safe default; change in the JSON config.
    stt_model: str = "base.en"      # model name or local model folder
    stt_device: str = "cpu"         # "cpu" or "cuda"
    stt_compute_type: str = "int8"  # "int8", "int8_float16", "float16", ...
    stt_beam_size: int = 1          # 1 = fastest (greedy search)
    stt_model_dir: str = "models"   # where downloaded models are cached (git-ignored)
    stt_temperature: tuple = FALLBACK_TEMPERATURES  # tried in order; one value = no retries
    stt_use_initial_prompt: bool = False            # opt-in: biases results towards the prompt
    stt_initial_prompt: str = VALORANT_PROMPT
    # Translation (CTranslate2, CPU). The NLLB model is licensed for NON-COMMERCIAL use only.
    translation_backend: str = "nllb"
    translation_model_dir: str = "models/nllb-200-distilled-600M-ct2-int8"  # local folder
    translation_compute_type: str = "int8"
    translation_cpu_threads: int = 4   # physical cores of the development PC
    translation_beam_size: int = 4     # better wording than 1 in our samples, but slower
    translation_max_input_chars: int = 500
    translation_use_glossary: bool = True  # master switch for term pre/post-processing
    translation_game_mode: bool = True     # context-aware Valorant terms (only when the sentence has a game signal)
    translation_repetition_penalty: float = 1.0   # 1.0 = off (see docs/DECISIONS.md 37)
    translation_no_repeat_ngram_size: int = 0     # 0 = off
    # Shutdown / logging
    join_timeout_seconds: float = 2.0
    log_dir: str = "logs"
    log_level: str = "INFO"


def validate_config(config: Config) -> None:
    """Raise ValueError if a value is out of range."""
    for name in ("audio_queue_size", "speech_queue_size", "text_queue_size",
                 "max_subtitle_lines"):
        if getattr(config, name) < 1:
            raise ValueError(f"{name} must be >= 1")
    for name in ("stt_model", "stt_device", "stt_compute_type"):
        if not getattr(config, name).strip():
            raise ValueError(f"{name} must not be empty")
    for name in ("overlay_margin_left", "overlay_margin_bottom"):
        if getattr(config, name) < 0:
            raise ValueError(f"{name} must be >= 0")
    if config.overlay_screen < -1:
        raise ValueError("overlay_screen must be -1 (primary) or a monitor index")
    if config.overlay_max_width < 50:
        raise ValueError("overlay_max_width must be >= 50")
    for name in ("overlay_max_height", "overlay_font_size"):
        if getattr(config, name) < 1:
            raise ValueError(f"{name} must be >= 1")
    if not 0.0 <= config.overlay_background_opacity <= 1.0:
        raise ValueError("overlay_background_opacity must be between 0 and 1")
    if not 0.0 < config.vad_threshold < 1.0:
        raise ValueError("vad_threshold must be between 0 and 1")
    for name in ("vad_min_silence_ms", "vad_min_speech_ms", "vad_block_frames"):
        if getattr(config, name) < 1:
            raise ValueError(f"{name} must be >= 1")
    for name in ("vad_pad_ms", "vad_warmup_frames"):
        if getattr(config, name) < 0:
            raise ValueError(f"{name} must be >= 0")
    if config.stt_beam_size < 1:
        raise ValueError("stt_beam_size must be >= 1")
    temperatures = config.stt_temperature
    if (not isinstance(temperatures, (list, tuple)) or not temperatures
            or any(isinstance(t, bool) or not isinstance(t, (int, float)) or not 0.0 <= t <= 1.0
                   for t in temperatures)):
        raise ValueError("stt_temperature must be a non-empty list of numbers between 0 and 1")
    if not isinstance(config.stt_use_initial_prompt, bool):
        raise ValueError("stt_use_initial_prompt must be true or false")
    if not isinstance(config.stt_initial_prompt, str):
        raise ValueError("stt_initial_prompt must be a string")
    if config.stt_use_initial_prompt and not config.stt_initial_prompt.strip():
        raise ValueError("stt_initial_prompt must not be empty when it is enabled")
    for name in ("translation_backend", "translation_model_dir", "translation_compute_type"):
        if not getattr(config, name).strip():
            raise ValueError(f"{name} must not be empty")
    for name in ("translation_cpu_threads", "translation_beam_size", "translation_max_input_chars"):
        if getattr(config, name) < 1:
            raise ValueError(f"{name} must be >= 1")
    for name in ("translation_use_glossary", "translation_game_mode"):
        if not isinstance(getattr(config, name), bool):
            raise ValueError(f"{name} must be true or false")
    if config.translation_repetition_penalty < 1.0:
        raise ValueError("translation_repetition_penalty must be >= 1.0")
    if config.translation_no_repeat_ngram_size < 0:
        raise ValueError("translation_no_repeat_ngram_size must be >= 0")
    for name in ("sample_rate", "chunk_ms", "max_speech_seconds",
                 "subtitle_seconds", "join_timeout_seconds"):
        if getattr(config, name) <= 0:
            raise ValueError(f"{name} must be > 0")


def load_config(path=None) -> Config:
    """Return default settings, or defaults overridden by a JSON file."""
    values = {}
    if path is not None:
        with open(Path(path), encoding="utf-8") as f:
            values = json.load(f)
        known = {f.name for f in fields(Config)}
        unknown = set(values) - known
        if unknown:
            raise ValueError(f"unknown config keys: {sorted(unknown)}")
        if isinstance(values.get("stt_temperature"), list):   # JSON has no tuples
            values["stt_temperature"] = tuple(values["stt_temperature"])
    config = Config(**values)
    validate_config(config)
    return config
