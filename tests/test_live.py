"""Live pipeline tests: fake PyAudio device -> real capture code -> fake VAD, Whisper, translation."""
import logging
import threading
import time

import numpy as np
import pytest

from gamelingua.audio.capture import LoopbackCapture
from gamelingua.audio.vad import StreamingSegmenter
from gamelingua.config import Config
from gamelingua.integration import live_cli
from gamelingua.integration.live import ArrivalClock, SilenceGate, run_live
from gamelingua.integration.stream import OK, STT_FAILED, TRANSLATION_FAILED
from tests.test_capture import FakePyAudio
from tests.test_integration import fake_recognizer, fake_translator
from tests.test_vad_segmenter import CFG, EnergyClassifier, make_audio

BLOCK = 1440  # 30ms at 48kHz


class PlayingPyAudio(FakePyAudio):
    """A fake device that 'plays' a script of (seconds, loud?) in real time on its own thread.

    Quiet parts deliver no data at all, like a real loopback device. `fail_after` makes the
    stream inactive after the script, like an unplugged device.
    """

    def __init__(self, script, fail_after=False, **kwargs):
        super().__init__(**kwargs)
        self.script, self.fail_after = script, fail_after
        self.played = threading.Event()

    def open(self, **kwargs):
        stream = super().open(**kwargs)
        threading.Thread(target=self._play, args=(stream,), daemon=True).start()
        return stream

    def _play(self, stream):
        next_time = time.monotonic()
        for seconds, loud in self.script:
            for _ in range(int(seconds / 0.03)):
                next_time += 0.03
                time.sleep(max(0.0, next_time - time.monotonic()))
                if stream.stopped:
                    return
                if loud:
                    stream.push(value=12000, frames=BLOCK)
        if self.fail_after:
            stream.active = False
        self.played.set()


SCRIPT = [(0.3, False), (0.6, True), (0.9, False), (0.6, True), (0.9, False)]  # 2 utterances


def live(texts, script=SCRIPT, config=CFG, translate=lambda t: f"번역:{t}", pyaudio=None,
         duration=None, **kwargs):
    fake = pyaudio or PlayingPyAudio(script)
    recognizer, _ = fake_recognizer(texts, config)
    translator, _ = fake_translator(translate, config)
    kwargs.setdefault("classifier", EnergyClassifier())
    total = sum(s for s, _ in script)
    return run_live(config, recognizer, translator, duration=duration or total + 0.3,
                    capture_factory=lambda c, d: LoopbackCapture(c, d, pyaudio_module=fake),
                    **kwargs), fake


def test_live_audio_is_translated_while_capturing():
    seen = []
    fake = PlayingPyAudio(SCRIPT)
    result, _ = live(["first", "second"], pyaudio=fake,
                     on_segment=lambda s: seen.append((s.translated_text, fake.stream.stopped)))
    assert [s.status for s in result.run.segments] == [OK, OK]
    assert seen == [("번역:first", False), ("번역:second", False)]  # printed during the capture
    assert not result.capture_error and not result.run.timed_out and result.run.unfinished == 0
    assert fake.stream.closed and fake.terminated == 1
    for s in result.run.segments:
        # end of speech -> output includes the 0.48s of silence that ends an utterance
        assert 0.4 < s.vad_wait_seconds < 1.2
        assert s.latency_seconds >= s.vad_wait_seconds
    assert result.capture.queue_peak >= 1 and result.run.speech_peak >= 1


def test_silence_runs_no_stt_translation_or_vad_model():
    clf = EnergyClassifier()
    result, _ = live([], script=[(1.5, False)], classifier=clf)   # any STT call would fail
    assert result.run.stats.utterances == 0 and result.run.segments == []
    assert len(clf.calls) == result.vad_classified == 2           # only the lead-in blocks
    assert result.vad_skipped > 5 and result.audio_seconds > 1.0


def test_silence_gate_still_classifies_quiet_audio():
    clf = EnergyClassifier()
    gate = SilenceGate(clf, lead_blocks=1)
    zeros, quiet = np.zeros(1024, dtype=np.float32), np.full(1024, 1e-4, dtype=np.float32)
    for block in (zeros, zeros, zeros, quiet, zeros, zeros):
        assert len(gate.speech_probs(block)) == 2
    assert (gate.classified_blocks, gate.skipped_blocks) == (3, 3)


def test_models_are_loaded_before_the_device_is_opened():
    order = []

    class Recording(PlayingPyAudio):
        def open(self, **kwargs):
            order.append("open")
            return super().open(**kwargs)

    recognizer, stt = fake_recognizer(["a", "b"])
    translator, mt = fake_translator()
    model, backend = stt.return_value, mt.return_value
    stt.side_effect = lambda c: order.append("stt") or model
    mt.side_effect = lambda c: order.append("mt") or backend
    fake = Recording(SCRIPT)
    run_live(CFG, recognizer, translator, duration=0.3, classifier=EnergyClassifier(),
             capture_factory=lambda c, d: LoopbackCapture(c, d, pyaudio_module=fake))
    assert order == ["stt", "mt", "open"]


def test_continuous_speech_with_slow_translation_counts_losses():
    config = Config(vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=96,
                    speech_queue_size=1, text_queue_size=1)

    def slow(text):
        time.sleep(1.5)
        return "번역"

    result, _ = live(["x y"] * 6, script=[(0.4, True), (0.7, False)] * 6, config=config,
                     translate=slow)
    run = result.run
    assert run.stats.utterances == 6 and run.text_dropped >= 1 and run.text_peak == 1
    assert len(run.segments) + run.speech_dropped + run.text_dropped == 6
    assert run.unfinished == 0
    assert max(s.text_wait_seconds for s in run.segments) > 0.3


def test_device_failure_keeps_captured_utterances():
    fake = PlayingPyAudio(SCRIPT, fail_after=True)
    result, _ = live(["a", "b"], pyaudio=fake, duration=30)
    assert "stopped" in result.capture_error
    assert result.run.count(OK) == 2 and fake.terminated == 1


def test_device_open_failure_is_reported():
    result, fake = live([], pyaudio=PlayingPyAudio(SCRIPT, open_error=OSError("busy")))
    assert "cannot open" in result.capture_error and result.run.segments == []
    assert fake.terminated == 1


def test_stt_and_translation_errors_do_not_stop_the_stream():
    def broken(text):
        raise RuntimeError("boom")

    result, _ = live([RuntimeError("decode"), "hello"], translate=broken)
    assert [s.status for s in result.run.segments] == [STT_FAILED, TRANSLATION_FAILED]


def test_stop_event_ends_capture_and_finishes_pending_speech():
    stop = threading.Event()
    threading.Timer(0.8, stop.set).start()      # in the middle of the speech
    result, fake = live(["cut off"], script=[(5.0, True)], stop_event=stop)
    assert result.run.count(OK) == 1 and result.audio_seconds < 2.0
    assert fake.stream.closed and not any(t.name in ("stt", "translation") and t.is_alive()
                                          for t in threading.enumerate())


def test_stop_before_start_never_opens_the_device():
    stop = threading.Event()
    stop.set()
    result, fake = live([], stop_event=stop)
    assert fake.stream is None and result.audio_seconds == 0


def test_abort_skips_pending_utterances():
    stop, abort = threading.Event(), threading.Event()

    def slow(text):
        time.sleep(5.0)
        return "번역"

    config = Config(vad_min_silence_ms=480, vad_min_speech_ms=256, vad_pad_ms=96,
                    join_timeout_seconds=0.1)
    started = time.monotonic()
    result, _ = live(["a", "b"], config=config, translate=slow, stop_event=stop,
                     abort_event=abort, on_capture_stop=abort.set)
    assert result.run.aborted and result.run.unfinished == 2
    assert time.monotonic() - started < 5.0


def test_arrival_clock_maps_stream_time_and_stays_bounded():
    now = [0.0]
    clock = ArrivalClock(keep_seconds=1.0, clock=lambda: now[0])
    for i in range(3000):                               # chunk i covers 30ms, arrives in real time
        now[0] = (i + 1) * 0.03 + (0.2 if i == 2999 else 0.0)   # the last one is held back
        clock.add(480)
    # inside the late chunk: counted from the chunks before it, not from its late arrival
    assert clock.time_of(2999 * 0.03 + 0.01) == pytest.approx(2999 * 0.03 + 0.01)
    assert len(clock._ends) < 1100


def test_speech_end_time_excludes_padding():
    seg = StreamingSegmenter(CFG, EnergyClassifier())
    out = seg.process(make_audio([(1, False), (1, True), (1, False)])) + seg.flush()
    assert out[0].speech_end_time == pytest.approx(2.0, abs=0.04)
    assert out[0].end_time > out[0].speech_end_time


@pytest.fixture
def cli_env(monkeypatch, tmp_path):
    """Run the live CLI with a fake device and fake models; logs go to a temporary folder."""
    config_file = tmp_path / "config.json"
    config_file.write_text('{"log_dir": "%s", "vad_min_silence_ms": 480}'
                           % (tmp_path / "logs").as_posix(), "utf-8")
    fake = PlayingPyAudio(SCRIPT)
    monkeypatch.setattr("gamelingua.audio.capture._load_pyaudio", lambda: fake)
    monkeypatch.setattr(live_cli, "Recognizer", lambda c: fake_recognizer(["hello team", "go"], c)[0])
    monkeypatch.setattr(live_cli, "Translator", lambda c: fake_translator(lambda t: "안녕", c)[0])
    monkeypatch.setattr(live_cli, "SileroClassifier", lambda warmup: EnergyClassifier())
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield ["--config", str(config_file)], tmp_path
    for handler in list(root.handlers):  # undo setup_logging
        root.removeHandler(handler)
        handler.close()
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level)


def test_cli_prints_results_and_saves_no_text(cli_env, capsys):
    args, folder = cli_env
    assert live_cli.main(args + ["--seconds", "3.6"]) == 0
    out = capsys.readouterr().out
    assert "EN: hello team" in out and "KO: 안녕" in out
    assert "end of speech->output" in out and "lost utterances 0" in out and "cpu" in out
    log = (folder / "logs" / "app.log").read_text("utf-8")
    assert "status=ok" in log and "hello team" not in log and "안녕" not in log
    files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    assert files == ["config.json", "logs/app.log"]


def test_cli_list_and_unknown_device(cli_env, capsys):
    args, _ = cli_env
    assert live_cli.main(args + ["--list"]) == 0
    assert "* [10] Speakers [Loopback]" in capsys.readouterr().out
    assert live_cli.main(args + ["--device", "nothing"]) == 1
    captured = capsys.readouterr()
    assert "not found" in captured.err and "loading models" not in captured.out
