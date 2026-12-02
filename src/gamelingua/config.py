"""Application settings. Defaults live here; an optional JSON file can override them."""
import json
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass(frozen=True)
class Config:
    # Audio (16kHz mono is the input format of Whisper)
    sample_rate: int = 16000
    chunk_ms: int = 30
    # Queue sizes (maxsize). Small on purpose: old data is dropped, never accumulated.
    audio_queue_size: int = 100
    speech_queue_size: int = 3
    text_queue_size: int = 5
    # VAD
    max_speech_seconds: float = 10.0
    # Subtitles
    subtitle_seconds: float = 5.0
    max_subtitle_lines: int = 2
    # Language (MVP: English -> Korean only)
    source_language: str = "en"
    target_language: str = "ko"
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
    config = Config(**values)
    validate_config(config)
    return config
