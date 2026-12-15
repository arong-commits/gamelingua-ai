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
