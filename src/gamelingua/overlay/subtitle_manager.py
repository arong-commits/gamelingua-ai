"""Which subtitles are on screen, and when they expire.

    any thread : SubtitleManager.submit(text) -> small pending list + one queued signal
    UI thread  : SubtitleBuffer (add / expire) --changed(list)--> OverlayWindow

The pending list holds at most `max_subtitle_lines` texts and at most one wake-up signal is
queued, so nothing piles up while the UI thread is busy. One single-shot timer waits for the
next expiry, so nothing runs while nothing changes.
Subtitle text is kept in memory only and never logged.
"""
import math
import threading
import time
from collections import deque

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from gamelingua.config import Config

MAX_CHARS = 300   # only a few lines are ever visible; bounds the layout work per subtitle


class SubtitleBuffer:
    """Pure logic (no Qt): keeps the newest `max_items` subtitles for `seconds` each."""

    def __init__(self, seconds: float, max_items: int):
        self.seconds = seconds
        self._items = deque(maxlen=max_items)   # (expires_at, text), oldest first

    def add(self, text: str, now: float) -> bool:
        """Return False if there is nothing to show. A full buffer drops the oldest item."""
        text = " ".join(str(text).split())[:MAX_CHARS]
        if not text:
            return False
        self._items.append((now + self.seconds, text))
        return True

    def remove_expired(self, now: float) -> bool:
        removed = False
        while self._items and self._items[0][0] <= now:
            self._items.popleft()
            removed = True
        return removed

    def clear(self) -> None:
        self._items.clear()

    @property
    def texts(self) -> list:
        return [text for _, text in self._items]

    @property
    def next_expiry(self):
        return self._items[0][0] if self._items else None


class SubtitleManager(QObject):
    """Create it in the UI thread. `submit()` is the only method other threads may call."""

    changed = Signal(list)     # visible texts, oldest first; empty = hide the overlay
    _wake = Signal()

    def __init__(self, config: Config, clock=time.monotonic, parent=None):
        super().__init__(parent)
        self.buffer = SubtitleBuffer(config.subtitle_seconds, config.max_subtitle_lines)
        self._clock = clock
        self._lock = threading.Lock()                      # guards the four fields below
        self._pending = deque(maxlen=config.max_subtitle_lines)   # (submitted_at, text)
        self._waking = False
        self._closed = False
        self.replaced_count = 0        # texts replaced by newer ones before the UI saw them
        # Time from submit() until the UI thread handled it (UI thread only).
        self.delivered_count = 0
        self.delivery_total_seconds = 0.0
        self.delivery_max_seconds = 0.0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.PreciseTimer)   # the default may be off by 5% (0.25s)
        self._timer.timeout.connect(self.expire)
        # Queued: the slot always runs later, in the thread that owns this object.
        self._wake.connect(self._drain, Qt.QueuedConnection)

    def submit(self, text: str) -> None:
        """Show a translated line. Safe to call from a worker thread; never blocks on the UI."""
        with self._lock:
            if self._closed:
                return
            if len(self._pending) == self._pending.maxlen:
                self.replaced_count += 1
            self._pending.append((time.perf_counter(), text))
            if self._waking:
                return                 # a wake-up is already on its way
            self._waking = True
        self._wake.emit()

    @Slot()
    def _drain(self) -> None:
        with self._lock:
            items = list(self._pending)
            self._pending.clear()
            self._waking = False
        now = self._clock()
        changed = self.buffer.remove_expired(now)
        for submitted_at, text in items:
            delay = time.perf_counter() - submitted_at
            self.delivered_count += 1
            self.delivery_total_seconds += delay
            self.delivery_max_seconds = max(self.delivery_max_seconds, delay)
            changed = self.buffer.add(text, now) or changed
        if changed:
            self.changed.emit(self.buffer.texts)
        self._schedule()

    @Slot()
    def expire(self) -> None:
        if self.buffer.remove_expired(self._clock()):
            self.changed.emit(self.buffer.texts)
        self._schedule()

    def clear(self) -> None:
        with self._lock:
            self._pending.clear()
        self.buffer.clear()
        self._timer.stop()
        self.changed.emit([])

    def close(self) -> None:
        """Hide everything and ignore later submits (workers may still be finishing)."""
        with self._lock:
            self._closed = True
        self.clear()

    def _schedule(self) -> None:
        expiry = self.buffer.next_expiry
        if expiry is None:
            self._timer.stop()
        else:
            self._timer.start(max(0, math.ceil((expiry - self._clock()) * 1000)))
