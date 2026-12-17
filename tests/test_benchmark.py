"""Benchmark tools with fake models (no AI model, no audio device)."""
import json
import wave
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from gamelingua.benchmark import run as bench
from gamelingua.benchmark.probe import WhisperProbe
from gamelingua.benchmark.wer import word_errors
from tests.test_integration import fake_recognizer, fake_translator
from tests.test_vad_segmenter import CFG, EnergyClassifier, make_audio


@pytest.mark.parametrize("reference, hypothesis, expected", [
    ("Bye bye.", "bye, BYE", (0, 2)),
    ("rotate to B site", "locate to be safe", (3, 4)),
    ("two enemies", "two big enemies now", (2, 2)),
    ("nice one", "", (2, 2)),
])
def test_word_errors(reference, hypothesis, expected):
    assert word_errors(reference, hypothesis) == expected


def test_probe_counts_decoding_attempts_and_forwards_other_attributes():
    inner = MagicMock()
    inner.is_multilingual = False
    inner.generate.return_value = [SimpleNamespace(sequences_ids=[[1, 2, 3]], scores=[-2.0],
                                                   no_speech_prob=0.1)]
    model = SimpleNamespace(model=inner)
    probe = WhisperProbe()
    probe.attach(model)
    model.model.encode("features")
    model.model.generate("out", beam_size=1)
    model.model.generate("out", sampling_temperature=0.2)
    summary = probe.summary()
    assert model.model.is_multilingual is False
    assert (summary["encoder_calls"], summary["decode_calls"], summary["fallback_attempts"]) == (1, 2, 1)
    assert summary["attempts"][0]["avg_logprob"] == pytest.approx(-1.5)
    probe.reset()
    assert probe.summary()["decode_calls"] == 0


def write_wav(path, audio):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


@pytest.fixture
def items(tmp_path):
    write_wav(tmp_path / "a.wav", make_audio([(0.5, False), (1, True)]))
    manifest = {"items": [{"id": "a", "wav": "a.wav", "reference": "hello team"},
                          {"id": "t", "text": "Bye bye."}]}
    (tmp_path / "m.json").write_text(json.dumps(manifest), "utf-8")
    return bench.load_manifest(tmp_path / "m.json")


def probed(texts):
    return bench.ProbedRecognizer(fake_recognizer(texts)[0], WhisperProbe())


@pytest.mark.parametrize("bad", [
    {"items": []},
    {"items": [{"id": "a"}]},
    {"items": [{"id": "a", "text": "x", "wav": "y"}]},
    {"items": [{"id": "a", "text": "x"}, {"id": "a", "text": "y"}]},
])
def test_bad_manifest_is_rejected(tmp_path, bad):
    (tmp_path / "m.json").write_text(json.dumps(bad), "utf-8")
    with pytest.raises(ValueError):
        bench.load_manifest(tmp_path / "m.json")


def test_isolated_run_reports_wer_and_translation_only_items(items):
    records = bench.run_isolated(items, CFG, probed(["hello tea", "hello team"]), fake_translator()[0],
                                 repeat=2, classifier_factory=EnergyClassifier)
    assert [r["item"] for r in records] == ["a", "t", "a", "t"]
    assert all(r["status"] == "ok" for r in records) and "stt" not in records[1]
    summary = bench.summarize(items, records)
    assert summary["wer"]["errors"] == 1 and summary["wer"]["reference_words"] == 4
    assert summary["stt"]["count"] == 2 and summary["translation"]["count"] == 4
    assert summary["vad_wait"] is None


def test_realtime_run_measures_waits(items):
    records, queues = bench.run_realtime(items, CFG, probed(["hello team"]), fake_translator()[0],
                                         repeat=1, classifier_factory=EnergyClassifier)
    assert [(r["item"], r["status"]) for r in records] == [("a", "ok")]
    assert 0.2 < records[0]["vad_wait"] < 1.5 and records[0]["latency"] >= records[0]["vad_wait"]
    assert records[0]["diagnostics"] is not None and queues["unfinished"] == 0


def test_options_are_only_overridden_when_given():
    assert bench.stt_overrides(bench.parse_args(["m.json"])) == {}
    args = bench.parse_args(["m.json", "--temperature", "0", "--condition-on-previous-text", "off"])
    assert bench.stt_overrides(args) == {"temperature": [0.0], "condition_on_previous_text": False}


# ======================= measurement v2 (RED tests written before the implementation) =======================
from gamelingua.benchmark import wer as wer_mod  # noqa: E402  (module import: names are checked in tests)


def need(module, name):
    assert hasattr(module, name), f"not implemented: {module.__name__}.{name}"
    return getattr(module, name)


# ---- wer.py ----
def test_align_words_marks_equal_sub_del_ins():
    align = need(wer_mod, "align_words")
    assert align("a b c", "a x c") == [("equal", "a", "a"), ("sub", "b", "x"), ("equal", "c", "c")]
    assert align("a b c", "b c") == [("del", "a", None), ("equal", "b", "b"), ("equal", "c", "c")]
    assert align("a c", "a b c") == [("equal", "a", "a"), ("ins", None, "b"), ("equal", "c", "c")]


@pytest.mark.parametrize("reference, hypothesis", [
    ("rotate to B site", "locate to be safe"), ("two enemies", "two big enemies now"),
    ("nice one", ""), ("Bye bye.", "bye, BYE"), ("", "extra words")])
def test_align_words_error_count_equals_word_errors(reference, hypothesis):
    ops = [op for op, _, _ in need(wer_mod, "align_words")(reference, hypothesis)]
    assert sum(op != "equal" for op in ops) == word_errors(reference, hypothesis)[0]


def test_edge_errors_first_word_deleted():
    assert need(wer_mod, "edge_errors")("go now please", "now please") == {"first": "del", "last": "equal"}


def test_edge_errors_last_word_substituted():
    assert need(wer_mod, "edge_errors")("go now please", "go now police") == {"first": "equal", "last": "sub"}


def test_edge_errors_empty_reference_is_none():
    assert need(wer_mod, "edge_errors")("", "something") == {"first": None, "last": None}


def test_edge_errors_ignore_leading_and_trailing_insertions():
    assert need(wer_mod, "edge_errors")("b c", "x b c y") == {"first": "equal", "last": "equal"}


def test_edge_errors_all_words_missing():
    assert need(wer_mod, "edge_errors")("a b", "") == {"first": "del", "last": "del"}


# ---- manifest: segments and group ----
def write_manifest(tmp_path, entry):
    (tmp_path / "m.json").write_text(json.dumps({"items": [dict({"id": "a", "wav": "a.wav"}, **entry)]}), "utf-8")
    return tmp_path / "m.json"


def test_manifest_keeps_segments_and_group(tmp_path):
    segs = [{"start": 0.1, "end": 0.5}, {"start": 0.7, "end": 1.0}]
    item = bench.load_manifest(write_manifest(tmp_path, {"segments": segs, "group": "g1"}))[0]
    assert item["segments"] == segs and item["group"] == "g1"


@pytest.mark.parametrize("segments", [
    [{"start": 0.5, "end": 0.5}],                                  # empty
    [{"start": 0.6, "end": 0.2}],                                  # reversed
    [{"start": 0.1, "end": 0.6}, {"start": 0.5, "end": 0.9}],      # overlap
    [{"start": 0.7, "end": 1.0}, {"start": 0.1, "end": 0.5}],      # not sorted
    [{"start": "0.1", "end": 0.5}],                                # not a number
])
def test_manifest_rejects_bad_segments(tmp_path, segments):
    path = write_manifest(tmp_path, {"segments": segments})
    with pytest.raises(ValueError):
        bench.load_manifest(path)


# ---- ground truth ----
def sine(seconds, amp):
    t = np.arange(int(16000 * seconds)) / 16000
    return (amp * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def test_speech_bounds_finds_loud_part_within_10ms():
    audio = np.concatenate([np.zeros(3200, np.float32), sine(0.3, 0.001), sine(1.0, 0.5),
                            np.zeros(8000, np.float32)])        # 0.2s zeros, 0.3s quiet, 1s loud
    start, end = need(bench, "speech_bounds")(audio)
    assert start == pytest.approx(0.5, abs=0.011) and end == pytest.approx(1.5, abs=0.011)


def test_speech_bounds_of_digital_silence_is_none():
    assert need(bench, "speech_bounds")(np.zeros(16000, np.float32)) is None


def test_truth_segments_use_manifest_segments_first():
    item = {"id": "a", "segments": [{"start": 0.1, "end": 0.5}, {"start": 0.7, "end": 1.0}]}
    segs, source = need(bench, "truth_segments")(item, sine(2.0, 0.5))
    assert source == "manifest" and [tuple(s) for s in segs] == [(0.1, 0.5), (0.7, 1.0)]


def test_truth_segments_fall_back_to_energy_bounds():
    audio = np.concatenate([np.zeros(8000, np.float32), sine(1.0, 0.5), np.zeros(8000, np.float32)])
    segs, source = need(bench, "truth_segments")({"id": "a"}, audio)
    assert source == "energy" and len(segs) == 1
    assert segs[0][0] == pytest.approx(0.5, abs=0.011) and segs[0][1] == pytest.approx(1.5, abs=0.011)


# ---- noise ----
def test_add_noise_uses_reference_rms_when_given():
    audio = sine(4.0, 0.1)
    noise = bench.add_noise(audio, 20, seed=1, reference_rms=0.02) - audio
    assert float(np.sqrt(np.mean(noise ** 2))) == pytest.approx(0.02 / 10, rel=0.05)


def test_add_noise_without_reference_keeps_legacy_output():
    audio = sine(1.0, 0.3)
    rms = float(np.sqrt(np.mean(np.square(audio))))
    expected = np.clip(audio + np.random.default_rng(0).standard_normal(len(audio)) * rms / 10 ** 0.5,
                       -1, 1).astype(np.float32)
    assert np.array_equal(bench.add_noise(audio, 10), expected)


def test_legacy_load_audio_tail_stays_digital_silence(tmp_path):
    write_wav(tmp_path / "n.wav", sine(0.5, 0.3))
    audio = bench.load_audio(tmp_path / "n.wav", 10)
    assert not np.any(audio[-16000:])


def test_noise_mode_option_defaults_to_legacy_and_validates():
    assert bench.parse_args(["m.json"]).noise_mode == "legacy"
    assert bench.parse_args(["m.json", "--noise-mode", "stream"]).noise_mode == "stream"
    with pytest.raises(SystemExit):
        bench.parse_args(["m.json", "--noise-mode", "bogus"])


class RecordingClassifier(EnergyClassifier):
    def __init__(self, store):
        super().__init__()
        self.store = store

    def speech_probs(self, audio):
        self.store.append(np.array(audio))
        return super().speech_probs(audio)


def fast_pacing(monkeypatch):
    """No sleeping: the stream is fed as fast as possible (latency numbers are meaningless then)."""
    def fast(audio, chunk_samples, arrivals, **kw):
        if kw.get("on_start"):
            kw["on_start"](0.0)
        for begin in range(0, len(audio), chunk_samples):
            chunk = audio[begin:begin + chunk_samples]
            arrivals.add(len(chunk))
            yield chunk
    monkeypatch.setattr(bench, "paced_chunks", fast)


def classified_audio(items, monkeypatch, **kwargs):
    fast_pacing(monkeypatch)
    store = []
    bench.run_realtime(items, CFG, probed(["hello team"] * 5), fake_translator()[0], repeat=1,
                       classifier_factory=lambda: RecordingClassifier(store), **kwargs)
    return np.concatenate(store)


def test_stream_noise_mode_also_covers_the_tail(items, monkeypatch):
    audio = classified_audio(items, monkeypatch, snr_db=40, noise_mode="stream")
    assert np.any(audio[-8000:])        # the last half second is noisy, not zeros


def test_stream_noise_mode_is_deterministic_per_item(items, monkeypatch):
    first = classified_audio(items, monkeypatch, snr_db=40, noise_mode="stream")
    second = classified_audio(items, monkeypatch, snr_db=40, noise_mode="stream")
    assert np.array_equal(first, second)


# ---- pacing ----
def test_paced_chunks_reports_start_time():
    now = {"t": 10.0}
    started = []
    chunks_iter = bench.paced_chunks(np.zeros(1600, np.float32), 800, SimpleNamespace(add=lambda n: None),
                                     clock=lambda: now["t"], sleep=lambda d: now.update(t=now["t"] + d),
                                     on_start=started.append)
    next(chunks_iter)
    assert started == [10.0]


# ---- outcome matching (pure function) ----
def truth(item="a", segments=((0.0, 1.0),), offset=0.0, repeat=0, group=None):
    return {"id": item, "group": group or item, "offset": offset, "segments": list(segments),
            "repeat": repeat}


def rel(start=0.0, end=1.1, speech_end=1.0, release=1.2, forced=False, emitted_at=None, status="ok",
        ready_at=None):
    emitted_at = release if emitted_at is None else emitted_at
    return {"start_time": start, "end_time": end, "speech_end_time": speech_end,
            "release_stream_time": release, "forced_split": forced, "emitted_at": emitted_at,
            "status": status, "ready_at": emitted_at + 0.3 if ready_at is None else ready_at}


def match(items_, releases, t0=0.0, eff=512):
    return need(bench, "match_outcomes")(items_, releases, t0, eff)


LATENCIES = ("end_to_result", "vad_wait_stream", "vad_wait_wall", "vad_wait_vad_judged")


def test_ok_outcome_has_all_four_latencies():
    outcomes, gaps, triggers = match([truth(segments=[(0.5, 1.5)])], [rel(0.4, 1.6, 1.5, 1.7, emitted_at=101.75,
                                                                          ready_at=102.3)], t0=100.0)
    o = outcomes[0]
    assert (o["item"], o["repeat"], o["status"], o["forced"]) == ("a", 0, "ok", False)
    assert o["vad_wait_stream"] == pytest.approx(0.2)
    assert o["vad_wait_wall"] == pytest.approx(0.25)
    assert o["vad_wait_vad_judged"] == pytest.approx(0.2)
    assert o["end_to_result"] == pytest.approx(0.8)
    assert gaps == [] and triggers == []


def test_item_without_overlapping_release_is_missed_with_no_latency():
    outcomes, _, _ = match([truth()], [])
    assert outcomes[0]["status"] == "missed"
    assert all(outcomes[0][k] is None for k in LATENCIES)


@pytest.mark.parametrize("status", ["lost", "empty", "stt_failed", "translation_failed"])
def test_failed_releases_get_no_latency_values(status):
    release = rel(status=status)
    if status == "lost":
        release["ready_at"] = None
    outcomes, _, _ = match([truth()], [release])
    assert outcomes[0]["status"] == status
    assert all(outcomes[0][k] is None for k in LATENCIES)


def test_negative_latency_is_measurement_error_and_kept_unclamped():
    outcomes, _, _ = match([truth()], [rel(release=1.2, emitted_at=1.2, ready_at=0.5)])
    assert outcomes[0]["status"] == "measurement_error"
    assert outcomes[0]["end_to_result"] == pytest.approx(-0.5)


def test_forced_split_release_marks_the_outcome_forced():
    outcomes, _, _ = match([truth(segments=[(0.0, 2.0)])],
                           [rel(0.0, 1.0, 1.0, 1.1, forced=True), rel(1.0, 2.1, 2.0, 2.2)])
    assert outcomes[0]["forced"] is True and outcomes[0]["status"] == "ok"


def test_final_release_is_the_latest_one_overlapping_the_last_segment():
    outcomes, _, _ = match([truth(segments=[(0.0, 2.0)])],
                           [rel(0.0, 1.0, 1.0, 1.1), rel(1.0, 2.1, 2.0, 2.4)])
    assert outcomes[0]["vad_wait_stream"] == pytest.approx(0.4)


def test_release_overlapping_two_items_is_a_merge():
    items_ = [truth("a", [(0.5, 1.5)]), truth("b", [(0.5, 1.5)], offset=2.0)]
    outcomes, _, triggers = match(items_, [rel(1.0, 3.2, 3.0, 3.3)])
    assert triggers == []
    assert all(o["merged"] for o in outcomes)


def test_release_overlapping_nothing_is_a_false_trigger():
    outcomes, _, triggers = match([truth()], [rel(), rel(5.0, 5.5, 5.4, 5.6)])
    assert len(triggers) == 1 and outcomes[0]["status"] == "ok"


def split_case(gap_ms, split=True, eff=512):
    next_start = 1.0 + gap_ms / 1000
    first = rel(0.0, 1.05, 1.0, 1.1)
    second = rel(next_start - 0.04, next_start + 1.0, next_start + 0.9, next_start + 1.1)
    releases = [first, second] if split else [rel(0.0, next_start + 1.0, next_start + 0.9, next_start + 1.1)]
    return match([truth(segments=[(0.0, 1.0), (next_start, next_start + 0.9)])], releases, eff=eff)


@pytest.mark.parametrize("gap_ms, category", [(412, "i"), (450, "guard"), (512, "ii")])
def test_gap_category_boundaries_for_effective_silence_512(gap_ms, category):
    _, gaps, _ = split_case(gap_ms)
    assert len(gaps) == 1
    assert gaps[0]["category"] == category and gaps[0]["split"] is True
    assert gaps[0]["gap_ms"] == pytest.approx(gap_ms, abs=1e-6)
    assert (gaps[0]["item"], gaps[0]["repeat"]) == ("a", 0)


def test_gap_without_a_second_release_is_not_a_split():
    _, gaps, _ = split_case(600, split=False)
    assert gaps[0]["split"] is False and gaps[0]["category"] == "ii"


# ---- summary (pure function) ----
def outcomes_of(specs):
    """specs: (item, repeat, end_to_result or None for missed, optional group, forced)."""
    out = []
    for item, repeat, e2r, *rest in specs:
        group = rest[0] if rest else None
        releases = [] if e2r is None else [rel(forced=bool(len(rest) > 1 and rest[1]), ready_at=1.0 + e2r)]
        out += match([truth(item, repeat=repeat, group=group)], releases)[0]
    return out


def summarize(outcomes, gaps=(), triggers=(), non_speech=60.0):
    return need(bench, "summarize_outcomes")(outcomes, list(gaps), list(triggers), non_speech)


def test_latency_uses_item_medians_so_repeats_are_one_sample():
    summary = summarize(outcomes_of([("a", 0, 0.5), ("a", 1, 0.6), ("a", 2, 2.0), ("b", 0, 0.9)]))
    e2r = summary["outcome_latency"]["end_to_result"]
    assert e2r["count"] == 2 and e2r["max"] == pytest.approx(0.9)
    assert e2r["p50"] == pytest.approx(0.75)
    assert summary["units"] == 4 and summary["repeats"] == 3


def test_independent_samples_are_distinct_groups():
    summary = summarize(outcomes_of([("a", 0, 0.5, "g"), ("b", 0, 0.6, "g"), ("c", 0, 0.7)]))
    assert summary["independent_samples"] == 2


def test_under_1s_rate_counts_failures_but_success_rate_does_not():
    summary = summarize(outcomes_of([("a", 0, 0.5), ("b", 0, 1.5), ("c", 0, None)]))
    assert summary["under_1s_rate"] == pytest.approx(1 / 3)
    assert summary["under_1s_success_rate"] == pytest.approx(1 / 2)
    assert summary["status_counts"]["missed"] == 1 and summary["status_counts"]["ok"] == 2


def test_forced_units_are_reported_separately_from_latency_stats():
    summary = summarize(outcomes_of([("a", 0, 0.5), ("b", 0, 5.0, None, True)]))
    assert summary["outcome_latency"]["end_to_result"]["count"] == 1
    assert summary["outcome_latency"]["end_to_result"]["max"] == pytest.approx(0.5)
    assert summary["forced"]["units"] == 1


def test_bootstrap_ci_is_deterministic_and_inside_the_data_range():
    outcomes = outcomes_of([(c, 0, v) for c, v in zip("abcd", (0.5, 0.6, 0.7, 0.9))])
    first, second = summarize(outcomes), summarize(outcomes)
    lo, hi = first["outcome_latency"]["end_to_result"]["ci95"]
    assert (first["outcome_latency"]["end_to_result"]["ci95"]
            == second["outcome_latency"]["end_to_result"]["ci95"])
    assert 0.5 <= lo <= hi <= 0.9


def test_false_triggers_are_reported_per_non_speech_minute():
    summary = summarize(outcomes_of([("a", 0, 0.5)]), triggers=[rel(5.0, 5.5), rel(7.0, 7.5)], non_speech=120.0)
    assert summary["false_triggers"] == 2
    assert summary["false_triggers_per_minute"] == pytest.approx(1.0)


def test_merge_count_is_reported():
    items_ = [truth("a", [(0.5, 1.5)]), truth("b", [(0.5, 1.5)], offset=2.0)]
    outcomes, _, _ = match(items_, [rel(1.0, 3.2, 3.0, 3.3)])
    assert summarize(outcomes)["merges"] == 1


def test_split_rates_by_category():
    def g(gap, category, split):
        return {"item": "a", "repeat": 0, "gap_ms": gap, "category": category, "split": split}

    gaps = [g(300, "i", True), g(300, "i", False), g(450, "guard", True),
            g(600, "ii", True), g(600, "ii", False), g(800, "ii", False)]
    split = summarize(outcomes_of([("a", 0, 0.5)]), gaps=gaps)["split"]
    assert (split["i"]["gaps"], split["i"]["splits"]) == (2, 1) and split["i"]["rate"] == pytest.approx(0.5)
    assert (split["guard"]["gaps"], split["guard"]["splits"]) == (1, 1)
    by_gap = {float(k): v for k, v in split["ii"]["by_gap_ms"].items()}
    assert by_gap[600.0] == pytest.approx(0.5) and by_gap[800.0] == pytest.approx(0.0)


# ---- WER summary: first/last word losses ----
def test_wer_summary_counts_first_and_last_word_losses(items):
    records = [{"item": "a", "repeat": 0, "status": "ok", "en": "tea team"},     # first word substituted
               {"item": "a", "repeat": 1, "status": "ok", "en": "hello"}]        # last word deleted
    wer = bench.summarize(items, records)["wer"]
    assert wer["first_word_losses"] == 1 and wer["last_word_losses"] == 1


# ---- run_realtime integration ----
def test_realtime_summary_has_measurement_v2_fields(items):
    measurement = {}
    records, queues = bench.run_realtime(items, CFG, probed(["hello team"]), fake_translator()[0],
                                         repeat=1, classifier_factory=EnergyClassifier,
                                         measurement=measurement)
    summary = bench.summarize(items, records, measurement=measurement)
    assert summary["measurement_version"] == 2
    assert "end_to_result" in summary["latency_definition"] and "overlay" in summary["latency_definition"]
    assert summary["under_1s_rate"] is not None
    assert summary["status_counts"]["ok"] == 1


# ---- review fixes ----
def test_format_report_works_with_v2_summary(items):
    measurement = {}
    records, queues = bench.run_realtime(items, CFG, probed(["hello team"]), fake_translator()[0],
                                         repeat=1, classifier_factory=EnergyClassifier,
                                         measurement=measurement)
    summary = bench.summarize(items, records, measurement=measurement)
    assert "end_to_result" in summary["outcome_latency"]
    assert summary["latency"] is None or "avg" in summary["latency"]    # v1 describe result
    report = {"records": records, "summary": summary, "queues": queues,
              "resources": {"cpu_cores": 1.0, "seconds": 3.0, "memory_loaded_mb": 1, "memory_peak_mb": 2}}
    text = bench.format_report(report)
    assert isinstance(text, str) and "end_to_result (overlay not included)" in text


def test_under_1s_rate_counts_forced_units_and_reports_by_kind():
    summary = summarize(outcomes_of([("a", 0, 0.5), ("b", 0, 0.5, None, True)]))
    assert summary["under_1s_rate"] == pytest.approx(1.0)
    assert summary["under_1s_by_kind"] == {"normal": pytest.approx(1.0), "forced": pytest.approx(1.0),
                                           "merged": None}


def test_under_1s_by_kind_denominators_are_per_kind():
    summary = summarize(outcomes_of([("a", 0, 0.5), ("b", 0, 1.5, None, True)]))
    assert summary["under_1s_rate"] == pytest.approx(0.5)
    assert summary["under_1s_by_kind"]["normal"] == pytest.approx(1.0)
    assert summary["under_1s_by_kind"]["forced"] == pytest.approx(0.0)


def test_merged_units_are_excluded_from_latency_stats_and_reported_separately():
    items_ = [truth("a", [(0.5, 1.5)]), truth("b", [(0.5, 1.5)], offset=2.0)]
    merged, _, _ = match(items_, [rel(1.0, 3.7, 3.5, 3.8)])
    summary = summarize(merged + outcomes_of([("c", 0, 0.5)]))
    assert summary["merged_units"] == 2
    assert summary["outcome_latency"]["end_to_result"]["count"] == 1
    assert summary["outcome_latency"]["end_to_result"]["max"] == pytest.approx(0.5)
    assert summary["merged_end_to_result"]["count"] == 2
    assert summary["under_1s_success_rate"] == pytest.approx(1.0)       # only the normal unit
    assert summary["under_1s_rate"] == pytest.approx(2 / 3)             # merged units stay in the rate


def test_negative_latency_of_merged_unit_is_still_measurement_error():
    items_ = [truth("a", [(0.5, 1.5)]), truth("b", [(0.5, 1.5)], offset=2.0)]
    # b's speech lasts until stream 3.5, but this release was made at 3.3: impossible
    outcomes, _, _ = match(items_, [rel(1.0, 3.2, 3.0, 3.3)])
    b = next(o for o in outcomes if o["item"] == "b")
    assert b["merged"] is True
    assert b["status"] == "measurement_error"
    assert b["vad_wait_stream"] == pytest.approx(-0.2)          # kept, not clamped


def test_release_that_only_touches_the_last_segment_with_padding_does_not_count_as_final():
    outcomes, _, _ = match([truth(segments=[(0.0, 1.0), (2.0, 3.0)])],
                           [rel(0.0, 2.1, 1.0, 1.2)])    # speech ended at 1.0; padding reaches 2.1
    assert outcomes[0]["status"] == "missed"


def test_manifest_segment_beyond_wav_length_is_rejected():
    item = {"id": "a", "segments": [{"start": 0.2, "end": 1.5}]}
    with pytest.raises(ValueError):
        need(bench, "truth_segments")(item, sine(1.0, 0.5))


def test_manifest_segment_ending_at_wav_length_is_accepted():
    segs, source = need(bench, "truth_segments")({"id": "a", "segments": [{"start": 0.2, "end": 1.0}]},
                                                 sine(1.0, 0.5))
    assert source == "manifest" and len(segs) == 1


def test_item_without_truth_is_left_out_and_counted(tmp_path, monkeypatch):
    fast_pacing(monkeypatch)
    write_wav(tmp_path / "a.wav", make_audio([(0.5, False), (1, True)]))
    write_wav(tmp_path / "s.wav", np.zeros(16000, np.float32))
    manifest = {"items": [{"id": "a", "wav": "a.wav", "reference": "hello team"},
                          {"id": "s", "wav": "s.wav"}]}
    (tmp_path / "m.json").write_text(json.dumps(manifest), "utf-8")
    both = bench.load_manifest(tmp_path / "m.json")
    measurement = {}
    records, _ = bench.run_realtime(both, CFG, probed(["hello team"]), fake_translator()[0], repeat=2,
                                    classifier_factory=EnergyClassifier, measurement=measurement)
    summary = bench.summarize(both, records, measurement=measurement)
    assert summary["no_truth_units"] == 2
    assert summary["units"] == 2                                       # only item a, two repeats


def test_ci_reports_how_many_groups_were_resampled():
    summary = summarize(outcomes_of([("a", 0, 0.5, "g"), ("b", 0, 0.6, "g"), ("c", 0, 0.7), ("d", 0, 0.9)]))
    assert summary["outcome_latency"]["end_to_result"]["ci_groups"] == 3


def test_second_release_starting_after_the_next_segment_is_not_a_split():
    first = rel(0.0, 1.05, 1.0, 1.1)
    late = rel(2.6, 3.0, 2.9, 3.1)                                      # starts after next.end (2.5)
    _, gaps, _ = match([truth(segments=[(0.0, 1.0), (1.6, 2.5)])], [first, late])
    assert len(gaps) == 1 and gaps[0]["split"] is False


# ======================= measurement integrity U1 (RED tests written before the implementation) =======================
# ---- A. pause split vs. split inside one truth segment (effective silence 512 ms, 300 ms pause = category i) ----
def u1_forced_inside_gaps():
    releases = [rel(0.0, 9.98, 9.98, 10.0, forced=True), rel(9.98, 13.6, 13.5, 13.7)]
    return match([truth(segments=[(0.0, 12.0), (12.3, 13.5)])], releases)[1]


def u1_pause_gaps(*releases):
    return match([truth(segments=[(0.0, 2.0), (2.3, 3.0)])], list(releases))[1]


def u1_intra_releases():
    return rel(0.0, 1.424, 1.2, 1.712), rel(1.75, 3.224, 3.0, 3.512)


def u1_late_split_releases():
    # Speech ends 20 ms before the truth end; the weak onset after the pause is only detected after
    # the 512 ms of VAD silence are over (release 2.5 >= 1.98 + 0.512).
    return rel(0.0, 2.204, 1.98, 2.5), rel(2.512, 3.224, 3.0, 3.512)


def test_u1_forced_cut_inside_previous_segment_is_not_a_pause_split():
    gaps = u1_forced_inside_gaps()
    assert len(gaps) == 1 and gaps[0]["category"] == "i"
    assert gaps[0]["split"] is False


def test_u1_pause_split_with_speech_end_20ms_before_truth_end_is_still_a_split():
    gaps = u1_pause_gaps(*u1_late_split_releases())
    assert len(gaps) == 1 and gaps[0]["category"] == "i"
    assert gaps[0]["split"] is True


def test_u1_weak_word_ending_whose_silence_reaches_the_pause_is_still_a_split():
    # 1.75 + 0.512 = 2.262: the silence that released the utterance overlaps the pause (2.0, 2.3)
    gaps = u1_pause_gaps(rel(0.0, 1.974, 1.75, 2.27), rel(2.272, 3.224, 3.0, 3.512))
    assert len(gaps) == 1 and gaps[0]["category"] == "i"
    assert gaps[0]["split"] is True


def test_u1_split_whose_silence_ends_inside_previous_segment_is_not_a_pause_split():
    # 1.2 + 0.512 = 1.712 <= 2.0: the VAD split in the middle of the first truth segment
    gaps = u1_pause_gaps(*u1_intra_releases())
    assert len(gaps) == 1 and gaps[0]["category"] == "i"
    assert gaps[0]["split"] is False


def test_u1_forced_cut_inside_the_pause_is_a_split():
    releases = [rel(0.0, 2.15, 2.15, 2.2, forced=True), rel(2.15, 3.1, 3.0, 3.6)]
    gaps = u1_pause_gaps(*releases)
    assert len(gaps) == 1 and gaps[0]["category"] == "i"
    assert gaps[0]["split"] is True


def test_u1_real_pause_split_after_an_intra_segment_split_is_still_detected():
    gaps = u1_pause_gaps(rel(0.0, 1.424, 1.2, 1.712), rel(1.75, 2.224, 2.0, 2.512), rel(2.528, 3.224, 3.0, 3.512))
    assert len(gaps) == 1 and gaps[0]["split"] is True


def test_u1_intra_segment_split_flag_is_true_for_split_inside_previous_segment():
    assert u1_pause_gaps(*u1_intra_releases())[0]["intra_segment_split"] is True


def test_u1_intra_segment_split_flag_is_false_for_a_real_pause_split():
    gaps = u1_pause_gaps(*u1_late_split_releases())
    assert gaps[0]["intra_segment_split"] is False


def test_u1_intra_segment_split_flag_is_false_without_any_split():
    gaps = u1_pause_gaps(rel(0.0, 3.1, 3.0, 3.6))
    assert gaps[0]["intra_segment_split"] is False


def test_u1_summary_counts_intra_segment_splits_per_category():
    gaps = u1_pause_gaps(*u1_intra_releases())
    split = summarize(outcomes_of([("a", 0, 0.5)]), gaps=gaps)["split"]
    assert split["i"]["intra_segment_splits"] == 1
    assert split["guard"]["intra_segment_splits"] == 0 and split["ii"]["intra_segment_splits"] == 0


# Review fixes: where the *next* release starts decides between a pause split and an intra split.
def u1_early_silence_gaps(offset=0.0):
    # The silence that released R1 ended at 1.962, before the truth end 2.0, but R2 only starts in
    # the pause (2.0, 2.8): the boundary between the two releases is in the pause.
    releases = [rel(offset, offset + 1.674, offset + 1.45, offset + 1.962),
                rel(offset + 2.576, offset + 3.724, offset + 3.5, offset + 4.012)]
    return match([truth(segments=[(0.0, 2.0), (2.8, 3.5)], offset=offset)], releases)[1]


def test_u1_early_silence_with_next_release_starting_in_the_pause_is_a_split():
    gaps = u1_early_silence_gaps()
    assert len(gaps) == 1 and gaps[0]["split"] is True
    assert gaps[0]["intra_segment_split"] is False


def test_u1_intra_split_with_discarded_tail_and_next_release_after_the_pause_is_a_split():
    # The tail 1.808-2.0 (192 ms < min speech 250 ms) is discarded; the next onset is detected late.
    releases = [rel(0.0, 1.424, 1.2, 1.712), rel(2.816, 3.724, 3.5, 4.012)]
    gaps = match([truth(segments=[(0.0, 2.0), (2.8, 3.5)])], releases)[1]
    assert len(gaps) == 1 and gaps[0]["split"] is True


def test_u1_forced_cut_inside_next_segment_is_not_a_pause_split():
    releases = [rel(0.0, 2.6, 2.28, 2.6, forced=True), rel(2.6, 3.724, 3.5, 4.012)]
    gaps = match([truth(segments=[(0.0, 2.0), (2.3, 3.5)])], releases)[1]
    assert len(gaps) == 1 and gaps[0]["split"] is False


def test_u1_only_the_gap_that_was_cut_is_a_split():
    releases = [rel(0.0, 2.224, 2.0, 2.512), rel(2.576, 6.324, 6.1, 6.612)]
    gaps = match([truth(segments=[(0.0, 2.0), (2.8, 4.8), (5.1, 6.1)])], releases)[1]
    assert [g["split"] for g in gaps] == [True, False]


def test_u1_early_silence_split_is_detected_with_an_item_offset():
    gaps = u1_early_silence_gaps(offset=10.0)
    assert len(gaps) == 1 and gaps[0]["split"] is True
    assert gaps[0]["intra_segment_split"] is False


def test_u1_pause_split_after_a_forced_cut_inside_previous_segment_is_detected():
    releases = [rel(0.0, 9.984, 9.984, 9.984, forced=True), rel(9.984, 12.224, 12.0, 12.512),
                rel(12.576, 14.024, 13.8, 14.312)]
    gaps = match([truth(segments=[(0.0, 12.0), (12.8, 13.8)])], releases)[1]
    assert len(gaps) == 1 and gaps[0]["split"] is True


# ---- B. end offsets of the final release (tolerance 42 ms) ----
def u1_end_outcome(speech_end, end, status="ok", offset=0.0):
    release = rel(offset + 0.4, offset + end, offset + speech_end, offset + 2.8, status=status)
    return match([truth(segments=[(0.5, 2.0)], offset=offset)], [release])[0][0]


@pytest.mark.parametrize("speech_end, end, early, truncated", [
    (1.7, 2.1, True, False),        # VAD judged the end early, padding kept the STT input whole
    (1.7, 1.9, True, True),         # both
    (1.98, 2.1, False, False),      # 20 ms early: inside the tolerance
    (1.93, 1.93, True, True),       # 70 ms early: outside the tolerance
    (1.98, 1.98, False, False),     # STT input 20 ms short (no padding): inside the tolerance
    (1.93, 1.98, True, False),      # VAD end outside the tolerance, STT input 20 ms short: inside
])
def test_u1_end_offsets_and_truncation_flags(speech_end, end, early, truncated):
    o = u1_end_outcome(speech_end, end)
    assert o["status"] == "ok"
    assert o["vad_end_offset"] == pytest.approx(speech_end - 2.0)
    assert o["stt_end_offset"] == pytest.approx(end - 2.0)
    assert o["vad_end_early"] is early
    assert o["stt_input_truncated"] is truncated


def test_u1_end_offsets_use_the_item_offset_in_the_stream():
    o = u1_end_outcome(1.7, 2.1, offset=10.0)
    assert o["vad_end_offset"] == pytest.approx(-0.3) and o["stt_end_offset"] == pytest.approx(0.1)


def test_u1_end_offsets_are_reported_for_a_failed_final_release():
    o = u1_end_outcome(1.7, 1.9, status="stt_failed")
    assert o["status"] == "stt_failed"
    assert o["vad_end_early"] is True and o["stt_input_truncated"] is True


def test_u1_end_offsets_are_none_without_a_final_release():
    o = match([truth()], [])[0][0]
    keys = ("vad_end_offset", "stt_end_offset", "vad_end_early", "stt_input_truncated")
    assert {k: o[k] for k in keys} == dict.fromkeys(keys)


# ---- C. fragments, segment coverage, truth source ----
U1_TWO = [(0.0, 1.0), (2.0, 3.0)]


def u1_fragment(status="lost"):
    return rel(0.0, 1.1, 1.0, 1.6, status=status)


def u1_last(status="ok"):
    return rel(1.9, 3.1, 3.0, 3.6, status=status)


def test_u1_lost_leading_fragment_is_reported_while_status_stays_ok():
    o = match([truth(segments=U1_TWO)], [u1_fragment(), u1_last()])[0][0]
    assert o["status"] == "ok"
    assert o["fragment_failures"] == {"lost": 1}


def test_u1_fragment_failures_are_counted_per_status():
    releases = [rel(0.0, 0.5, 0.4, 0.95, status="empty"), rel(0.5, 0.8, 0.7, 1.3, status="empty"),
                rel(0.8, 1.1, 1.0, 1.6, status="stt_failed"), u1_last()]
    o = match([truth(segments=U1_TWO)], releases)[0][0]
    assert o["fragment_failures"] == {"empty": 2, "stt_failed": 1}


def test_u1_no_fragment_failures_is_an_empty_dict():
    o = match([truth(segments=U1_TWO)], [u1_fragment("ok"), u1_last()])[0][0]
    assert o["fragment_failures"] == {}


def test_u1_failed_final_release_is_not_a_fragment_failure():
    o = match([truth(segments=U1_TWO)], [u1_fragment("ok"), u1_last("translation_failed")])[0][0]
    assert o["status"] == "translation_failed" and o["fragment_failures"] == {}


def test_u1_without_a_final_release_every_overlapping_failure_is_a_fragment_failure():
    o = match([truth(segments=U1_TWO)], [u1_fragment("empty")])[0][0]
    assert o["status"] == "missed" and o["fragment_failures"] == {"empty": 1}


def test_u1_release_of_another_item_is_not_a_fragment_failure():
    o = match([truth(segments=U1_TWO)], [u1_fragment("ok"), u1_last(), rel(8.0, 9.0, 8.9, 9.5, status="lost")])[0][0]
    assert o["fragment_failures"] == {}


def test_u1_middle_segment_without_a_release_is_counted_as_not_hit():
    o = match([truth(segments=[(0.0, 1.0), (2.0, 3.0), (4.0, 5.0)])],
              [u1_fragment("ok"), rel(3.9, 5.1, 5.0, 5.6)])[0][0]
    assert o["status"] == "ok"
    assert (o["segments_hit"], o["segments_total"]) == (2, 3)


def test_u1_only_ok_releases_hit_a_segment():
    o = match([truth(segments=U1_TWO)], [u1_fragment(), u1_last()])[0][0]
    assert (o["segments_hit"], o["segments_total"]) == (1, 2)


def test_u1_missed_item_has_no_segment_hit():
    o = match([truth(segments=U1_TWO)], [])[0][0]
    assert (o["segments_hit"], o["segments_total"], o["fragment_failures"]) == (0, 2, {})


@pytest.mark.parametrize("source", ["manifest", "energy"])
def test_u1_truth_source_is_copied_from_the_truth_item(source):
    o = match([dict(truth(), source=source)], [rel()])[0][0]
    assert o["truth_source"] == source


def test_u1_truth_source_is_none_when_the_truth_item_has_no_source():
    o = match([truth()], [rel()])[0][0]
    assert o["truth_source"] is None


def test_u1_realtime_outcomes_carry_the_truth_source(tmp_path, monkeypatch):
    fast_pacing(monkeypatch)
    write_wav(tmp_path / "a.wav", make_audio([(0.5, False), (1, True)]))
    write_wav(tmp_path / "b.wav", make_audio([(0.5, False), (1, True)]))
    manifest = {"items": [{"id": "a", "wav": "a.wav"},
                          {"id": "b", "wav": "b.wav", "segments": [{"start": 0.5, "end": 1.5}]}]}
    (tmp_path / "m.json").write_text(json.dumps(manifest), "utf-8")
    measurement = {}
    bench.run_realtime(bench.load_manifest(tmp_path / "m.json"), CFG, probed(["hello team"] * 10),
                       fake_translator()[0], repeat=1, classifier_factory=EnergyClassifier,
                       measurement=measurement)
    sources = {o["item"]: o["truth_source"] for o in measurement["outcomes"]}
    assert sources == {"a": "energy", "b": "manifest"}


# ---- D. invariants and error cause ----
def u1_cause_outcome(release, emitted_at, ready_at, speech_end):
    """One ok release against truth (0, 1): stream position of the true end is 1.0, t0 = 0."""
    return match([truth()], [rel(0.0, 1.6, speech_end, release, emitted_at=emitted_at, ready_at=ready_at)])[0][0]


def test_u1_release_before_vad_judged_end_is_a_code_bug():
    o = u1_cause_outcome(release=1.3, emitted_at=1.3, ready_at=1.8, speech_end=1.5)
    assert o["status"] == "measurement_error"
    assert o["vad_wait_vad_judged"] == pytest.approx(-0.2)          # raw value, not clamped
    assert o["invariant_violations"] == ["vad_judged_negative"]
    assert o["error_cause"] == "code_bug"


def test_u1_wall_far_before_stream_is_a_timing_mapping_error_even_with_status_ok():
    o = u1_cause_outcome(release=1.5, emitted_at=1.3, ready_at=1.6, speech_end=1.0)
    assert o["status"] == "ok"                                      # no negative delay: status unchanged
    assert o["invariant_violations"] == ["wall_before_stream"]
    assert o["error_cause"] == "timing_mapping"


def test_u1_result_before_release_is_a_timing_mapping_error():
    o = u1_cause_outcome(release=1.2, emitted_at=1.2, ready_at=1.1, speech_end=1.0)
    assert o["status"] == "ok"
    assert o["invariant_violations"] == ["result_before_release"]
    assert o["error_cause"] == "timing_mapping"


def test_u1_wall_before_stream_within_one_frame_is_not_a_violation():
    o = u1_cause_outcome(release=1.5, emitted_at=1.48, ready_at=1.8, speech_end=1.0)    # 20 ms
    assert o["status"] == "ok"
    assert o["invariant_violations"] == [] and o["error_cause"] is None


@pytest.mark.parametrize("emitted_at, violations", [
    (1.470, []),                            # wall - stream = -30 ms: inside the 33 ms tolerance
    (1.464, ["wall_before_stream"]),        # wall - stream = -36 ms: outside
])
def test_u1_wall_before_stream_tolerance_boundary(emitted_at, violations):
    o = u1_cause_outcome(release=1.5, emitted_at=emitted_at, ready_at=1.8, speech_end=0.98)
    assert o["invariant_violations"] == violations


def test_u1_float_noise_in_equal_times_is_not_a_violation():
    o = u1_cause_outcome(release=1.5, emitted_at=1.5, ready_at=1.5 - 1e-9, speech_end=1.5 + 1e-9)
    assert o["invariant_violations"] == []


def test_u1_release_before_the_truth_end_without_violation_is_unresolved_release():
    o = match([truth(segments=[(0.0, 2.0)])], [rel(0.0, 1.9, 1.5, 1.8, emitted_at=1.8, ready_at=2.3)])[0][0]
    assert o["status"] == "measurement_error"
    assert o["vad_wait_stream"] == pytest.approx(-0.2)              # raw values, not clamped
    assert o["vad_wait_wall"] == pytest.approx(-0.2)
    assert o["invariant_violations"] == []
    assert o["error_cause"] == "release_before_truth_unresolved"


def test_u1_measurement_error_without_a_known_cause_is_unresolved():
    o = u1_cause_outcome(release=1.01, emitted_at=0.99, ready_at=1.3, speech_end=0.9)   # wall - stream = -20 ms
    assert o["status"] == "measurement_error"
    assert o["vad_wait_wall"] == pytest.approx(-0.01)
    assert o["invariant_violations"] == []
    assert o["error_cause"] == "unresolved"


def test_u1_code_bug_has_priority_over_timing_mapping():
    o = u1_cause_outcome(release=1.3, emitted_at=1.1, ready_at=1.8, speech_end=1.5)
    assert sorted(o["invariant_violations"]) == ["vad_judged_negative", "wall_before_stream"]
    assert o["error_cause"] == "code_bug"


def test_u1_timing_mapping_has_priority_over_unresolved_release():
    o = u1_cause_outcome(release=0.9, emitted_at=0.6, ready_at=1.3, speech_end=0.5)
    assert o["status"] == "measurement_error"
    assert o["invariant_violations"] == ["wall_before_stream"]
    assert o["error_cause"] == "timing_mapping"


def test_u1_clean_ok_outcome_has_no_violation_and_no_cause():
    o = match([truth()], [rel()])[0][0]
    assert o["invariant_violations"] == [] and o["error_cause"] is None


# ---- E. integrity summary ----
def u1_integrity_outcomes():
    def one(item, releases, segments=((0.0, 2.0),)):
        return match([truth(item, segments)], releases)[0]

    def ok(speech_end=2.0, end=2.1, ready_at=2.8):
        return rel(0.0, end, speech_end, 2.5, ready_at=ready_at)

    two = [(0.0, 1.0), (2.0, 3.0)]
    return (one("intact", [ok()])
            + one("intact_slow", [ok(ready_at=3.5)])
            + one("fragment", [u1_fragment(), rel(1.9, 3.1, 3.0, 3.5, ready_at=3.8)], two)
            + one("vad_early", [ok(speech_end=1.7)])
            + one("truncated", [ok(speech_end=1.7, end=1.9)])
            + one("missing", [rel(1.9, 3.1, 3.0, 3.5, ready_at=3.8)], two)
            + one("mapping", [rel(0.0, 2.1, 2.0, 2.5, emitted_at=2.3, ready_at=2.8)])
            + one("error", [rel(0.0, 1.1, 0.99, 1.01, emitted_at=0.99, ready_at=1.3)], [(0.0, 1.0)])
            + one("missed", []))


def u1_integrity():
    return summarize(u1_integrity_outcomes())["integrity"]


def test_u1_integrity_units_keep_failures_and_measurement_errors_in_the_denominator():
    integrity = u1_integrity()
    assert integrity["units"] == 9 and integrity["ok"] == 7


def test_u1_integrity_ok_intact_excludes_every_kind_of_damage():
    integrity = u1_integrity()
    assert integrity["ok_intact"] == 2
    assert integrity["ok_intact_rate"] == pytest.approx(2 / 9)


def test_u1_integrity_under_1s_intact_rate_needs_intact_and_fast():
    assert u1_integrity()["under_1s_intact_rate"] == pytest.approx(1 / 9)


def test_u1_integrity_counts_end_truncations():
    integrity = u1_integrity()
    assert (integrity["vad_end_early"], integrity["stt_input_truncated"]) == (2, 1)


def test_u1_integrity_counts_fragment_failures_and_missing_segments():
    integrity = u1_integrity()
    assert integrity["with_fragment_failures"] == 1
    assert integrity["with_missing_segments"] == 3      # fragment (lost first), missing, missed


def test_u1_integrity_counts_causes_and_violations():
    integrity = u1_integrity()
    assert integrity["ok_with_invariant_violations"] == 1
    assert integrity["error_causes"] == {"timing_mapping": 1, "unresolved": 1}
    assert integrity["invariant_violations"] == {"wall_before_stream": 1}


def test_u1_existing_rates_and_status_counts_are_not_changed_by_integrity_problems():
    summary = summarize(u1_integrity_outcomes())
    assert summary["under_1s_rate"] == pytest.approx(6 / 9)
    assert summary["under_1s_success_rate"] == pytest.approx(6 / 7)
    counts = summary["status_counts"]
    assert (counts["ok"], counts["measurement_error"], counts["missed"]) == (7, 1, 1)


def u1_report(items, **summary_overrides):
    measurement = {"outcomes": outcomes_of([("a", 0, 0.5), ("b", 0, 0.7)]), "gaps": [], "false_triggers": [],
                   "non_speech_seconds": 60.0, "noise_mode": "legacy", "truth_sources": {}, "no_truth_units": 0,
                   "vad": {}, "gate": {}, "effective_min_silence_ms": 512, "neg_threshold": 0.35,
                   "block_frames": 4}
    summary = dict(bench.summarize(items, [], measurement=measurement), **summary_overrides)
    return {"records": [], "summary": summary, "queues": None,
            "resources": {"cpu_cores": 1.0, "seconds": 3.0, "memory_loaded_mb": 1, "memory_peak_mb": 2}}


def test_u1_format_report_prints_an_integrity_line(items):
    lines = bench.format_report(u1_report(items)).splitlines()
    assert any("integrity" in line for line in lines)


# ---- F. WER denominator ----
def test_u1_wer_counts_a_repeat_without_records_as_deletions(items):
    records = [{"item": "a", "repeat": 0, "status": "ok", "en": "hello tea"}]     # one substitution
    wer = bench.summarize(items, records, repeat=2)["wer"]
    assert wer["reference_words"] == 4
    assert wer["errors"] == 1 + 2
    assert len(wer["per_item"]["a"]) == 2


def test_u1_main_passes_the_repeat_count_to_the_wer_summary(items, tmp_path, monkeypatch):
    records = [{"item": "a", "repeat": 0, "status": "ok", "en": "hello tea"}]
    monkeypatch.setattr(bench, "load_config", lambda path: CFG)
    monkeypatch.setattr(bench, "build_recognizer", lambda *a: (probed(["warmup"]), {}))
    monkeypatch.setattr(bench, "Translator", lambda config: fake_translator()[0])
    monkeypatch.setattr(bench, "memory_mb", lambda: None)
    monkeypatch.setattr(bench, "run_isolated", lambda *a, **kw: records)
    output = tmp_path / "out"
    assert bench.main([str(tmp_path / "m.json"), "--repeat", "2", "--output", str(output)]) == 0
    reports = list(output.glob("*.json"))
    assert len(reports) == 1
    wer = json.loads(reports[0].read_text("utf-8"))["summary"]["wer"]
    assert (wer["reference_words"], wer["errors"]) == (4, 3)


# ---- G. truth end tolerance after resampling (one output sample) ----
def test_u1_manifest_segment_within_one_sample_of_the_wav_end_is_accepted_unchanged():
    end = 22052 / 22050                                     # 28 us past 16001 samples at 16 kHz
    item = {"id": "a", "segments": [{"start": 0.2, "end": end}]}
    segs, source = bench.truth_segments(item, np.zeros(16001, np.float32))
    assert source == "manifest" and segs == [(0.2, end)]


def test_u1_manifest_segment_1ms_beyond_the_wav_end_is_still_rejected():
    item = {"id": "a", "segments": [{"start": 0.2, "end": 16001 / 16000 + 0.001}]}
    with pytest.raises(ValueError):
        bench.truth_segments(item, np.zeros(16001, np.float32))


# ---- H. measurement version check ----
def test_u1_format_report_prints_v2_lines_for_a_newer_measurement_version(items):
    text = bench.format_report(u1_report(items, measurement_version=3))
    assert "end_to_result (overlay not included)" in text
