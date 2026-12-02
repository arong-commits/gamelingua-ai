"""Worker threads and clean shutdown. Real STT/translation workers will plug in here later."""
import logging
import queue
import threading

logger = logging.getLogger(__name__)


class Worker(threading.Thread):
    """Reads items from in_queue, calls process(item), sends the result to out_queue.

    An error in one item is logged and skipped; the thread keeps running (SRS NFR-08).
    """

    def __init__(self, name, process, in_queue, out_queue, stop_event):
        super().__init__(name=name, daemon=True)
        self.process = process
        self.in_queue = in_queue
        self.out_queue = out_queue
        self.stop_event = stop_event
        self.error_count = 0

    def run(self):
        logger.info("worker started")
        while not self.stop_event.is_set():
            try:
                item = self.in_queue.get(timeout=0.2)  # timeout lets us check stop_event
            except queue.Empty:
                continue
            try:
                result = self.process(item)
                if result is not None and self.out_queue is not None:
                    self.out_queue.put(result)
            except Exception:
                self.error_count += 1
                logger.exception("worker failed on one item; skipping it")
        logger.info("worker stopped")


class Pipeline:
    def __init__(self, join_timeout: float = 2.0):
        self.stop_event = threading.Event()
        self.join_timeout = join_timeout
        self.workers = []
        self.queues = []

    def add_queue(self, q):
        self.queues.append(q)
        return q

    def add_worker(self, name, process, in_queue, out_queue=None) -> Worker:
        worker = Worker(name, process, in_queue, out_queue, self.stop_event)
        self.workers.append(worker)
        return worker

    def start(self):
        for worker in self.workers:
            worker.start()

    def stop(self):
        """Signal all workers to stop, wait briefly, then log queue drop summaries."""
        self.stop_event.set()
        for worker in self.workers:
            if worker.is_alive():
                worker.join(timeout=self.join_timeout)
                if worker.is_alive():
                    logger.warning("worker '%s' did not stop in time", worker.name)
        for q in self.queues:
            q.log_summary()
