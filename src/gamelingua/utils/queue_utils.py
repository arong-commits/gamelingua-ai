"""Bounded queue that drops the OLDEST item when full (newest subtitle matters most)."""
import logging
import queue
import threading

logger = logging.getLogger(__name__)


class BoundedQueue:
    def __init__(self, name: str, maxsize: int):
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self.name = name
        self._queue = queue.Queue(maxsize=maxsize)
        self._lock = threading.Lock()  # make "drop + put + count" one step
        self.dropped_count = 0
        self.peak_size = 0             # largest backlog seen

    def put(self, item) -> bool:
        """Add an item. If the queue is full, drop the oldest one. Return True if dropped."""
        dropped = False
        with self._lock:
            while True:
                try:
                    self._queue.put_nowait(item)
                    break
                except queue.Full:
                    try:
                        self._queue.get_nowait()
                        dropped = True
                        self.dropped_count += 1
                    except queue.Empty:
                        pass  # a consumer just emptied it; try again
            self.peak_size = max(self.peak_size, self._queue.qsize())
            if dropped:
                self._log_drop()
        return dropped

    def get(self, timeout: float = 0.2):
        """Return the next item. Raise queue.Empty after `timeout` seconds."""
        return self._queue.get(timeout=timeout)

    def qsize(self) -> int:
        return self._queue.qsize()

    def _log_drop(self) -> None:
        # Log the first drop and then every 10th, so the log does not explode.
        if self.dropped_count == 1 or self.dropped_count % 10 == 0:
            logger.warning("queue '%s' dropped oldest item (total dropped: %d)",
                           self.name, self.dropped_count)

    def log_summary(self) -> None:
        logger.info("queue '%s' total dropped: %d", self.name, self.dropped_count)
