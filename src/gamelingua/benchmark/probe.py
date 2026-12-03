"""See what faster-whisper does inside one transcribe() call, without changing the product code.

faster-whisper calls `WhisperModel.model.encode()` once per 30s window and
`WhisperModel.model.generate()` once per decoding ATTEMPT. If an attempt looks bad
(average log probability < log_prob_threshold, or compression ratio too high) it calls
generate() again with a higher temperature. Counting these calls shows whether a slow
utterance was caused by such retries.
"""
import time


class _CountingModel:
    """Stands in front of the CTranslate2 model and records encode() / generate() calls."""

    def __init__(self, target, probe):
        self._target, self._probe = target, probe

    def __getattr__(self, name):
        return getattr(self._target, name)

    def encode(self, *args, **kwargs):
        start = time.perf_counter()
        result = self._target.encode(*args, **kwargs)
        # CTranslate2 may finish lazily on GPU; on CPU the call returns when the work is done.
        self._probe.encodes.append(time.perf_counter() - start)
        return result

    def generate(self, *args, **kwargs):
        start = time.perf_counter()
        results = self._target.generate(*args, **kwargs)
        attempt = {"temperature": kwargs.get("sampling_temperature", 0.0),
                   "seconds": time.perf_counter() - start}
        try:
            first = results[0]
            tokens = len(first.sequences_ids[0])
            # The same formula faster-whisper uses (length_penalty = 1).
            attempt.update(tokens=tokens, avg_logprob=first.scores[0] * tokens / (tokens + 1),
                           no_speech_prob=first.no_speech_prob)
        except (AttributeError, IndexError, TypeError):
            pass                       # unknown result type: keep the timing only
        self._probe.attempts.append(attempt)
        return results


class WhisperProbe:
    def __init__(self):
        self.reset()

    def attach(self, whisper_model) -> None:
        """`whisper_model` is a loaded faster_whisper.WhisperModel."""
        whisper_model.model = _CountingModel(whisper_model.model, self)

    def reset(self) -> None:
        self.encodes, self.attempts = [], []

    def summary(self) -> dict:
        return {
            "encoder_calls": len(self.encodes),
            "encoder_seconds": sum(self.encodes),
            "decode_calls": len(self.attempts),
            "decode_seconds": sum(a["seconds"] for a in self.attempts),
            # A temperature above 0 only happens after a rejected attempt.
            "fallback_attempts": sum(1 for a in self.attempts if a["temperature"] > 0),
            "attempts": list(self.attempts),
        }
