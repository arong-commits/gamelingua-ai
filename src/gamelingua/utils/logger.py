"""Logging setup. Use logging instead of print(). Never log API keys or raw speech."""
import logging
from pathlib import Path


def setup_logging(log_dir="logs", level="INFO") -> None:
    """Log to the console and to <log_dir>/app.log."""
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):  # avoid duplicate handlers on repeated calls
        root.removeHandler(handler)
        handler.close()
    for handler in (logging.StreamHandler(), logging.FileHandler(Path(log_dir) / "app.log", encoding="utf-8")):
        handler.setFormatter(fmt)
        root.addHandler(handler)
