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


# ======================= U2a measurement criteria (RED tests written before the implementation) =======================
# New fields only: status, status_counts, under_1s_*, outcome_latency and the v1 keys keep their meaning.
import math  # noqa: E402


def u2a_unit(item, group=None, repeat=0, wait=0.3, early=False, speech_end=None, end=None,
             emitted_gap=0.0, ready_back=None):
    """One outcome against truth (0, 2.0), t0 = 0. vad_wait_stream = wait (release - 2.0).

    early: the VAD judged the end at 1.7 (300 ms before the truth end, STT input still whole).
    emitted_gap: release - emitted_at (> 0.033 breaks I2). ready_back: emitted_at - ready_at (> 0 breaks I3).
    """
    speech_end = (1.7 if early else 2.0) if speech_end is None else speech_end
    end = (2.1 if early else speech_end + 0.224) if end is None else end
    release = 2.0 + wait
    emitted = release - emitted_gap
    ready = emitted + 0.3 if ready_back is None else emitted - ready_back
    return match([truth(item, [(0.0, 2.0)], repeat=repeat, group=group)],
                 [rel(0.0, end, speech_end, release, emitted_at=emitted, ready_at=ready)])[0][0]


def u2a_forced_unit(item, wait):
    releases = [rel(0.0, 1.0, 1.0, 1.0, forced=True), rel(1.0, 2.224, 2.0, 2.0 + wait)]
    return match([truth(item, [(0.0, 2.0)])], releases)[0][0]


def u2a_missed_unit(item="m"):
    return match([truth(item, [(0.0, 2.0)])], [])[0][0]


def u2a_merged_pair():
    items_ = [truth("m1", [(0.5, 1.5)]), truth("m2", [(0.5, 1.5)], offset=2.0)]
    return match(items_, [rel(1.0, 3.7, 3.5, 3.8)])[0]


def u2a_judgment(units, no_truth_units=0, gaps=()):
    return bench.summarize_outcomes(list(units), list(gaps), [], 60.0, no_truth_units=no_truth_units)["judgment"]


def u2a_official(units):
    return u2a_judgment(units)["vad_wait_stream"]["official"]


def u2a_measurement(outcomes, gaps=(), no_truth=0):
    return {"outcomes": list(outcomes), "gaps": list(gaps), "false_triggers": [], "non_speech_seconds": 60.0,
            "noise_mode": "legacy", "truth_sources": {}, "no_truth_units": no_truth, "vad": {}, "gate": {},
            "effective_min_silence_ms": 512, "neg_threshold": 0.35, "block_frames": 4}


def u2a_gap(group, split, item=None, repeat=0, category="i", observed=True):
    return {"item": item or group, "group": group, "repeat": repeat, "gap_ms": 300.0, "category": category,
            "split": split, "intra_segment_split": False, "observed": observed}


# ---- 1. measurement_revision ----
def test_u2a_realtime_summary_has_revision_2_next_to_version_2():
    summary = bench.summarize([], [], measurement=u2a_measurement([u2a_unit("a")]))
    assert summary["measurement_version"] == 2
    assert summary["measurement_revision"] == 2


def test_u2a_isolated_summary_has_no_measurement_revision():
    summary = bench.summarize([], [{"item": "a", "repeat": 0, "status": "ok", "en": "x"}])
    assert "measurement_revision" not in summary and "measurement_version" not in summary


# ---- 2. ok_covered and merged units ----
def u2a_covered(releases, segments=((0.0, 2.0),)):
    return match([truth(segments=list(segments))], list(releases))[0][0]


def test_u2a_clean_ok_unit_is_covered():
    assert u2a_covered([rel(0.0, 2.224, 2.0, 2.5)])["ok_covered"] is True


def test_u2a_vad_end_early_alone_does_not_make_a_unit_uncovered():
    o = u2a_covered([rel(0.0, 2.1, 1.7, 2.5)])
    assert o["vad_end_early"] is True and o["stt_input_truncated"] is False
    assert o["ok_covered"] is True


@pytest.mark.parametrize("name, build", [
    ("stt_input_truncated", lambda: u2a_covered([rel(0.0, 1.9, 1.7, 2.5)])),
    ("fragment_failure", lambda: u2a_covered([u1_fragment(), rel(1.9, 3.1, 3.0, 3.5)], U1_TWO)),
    ("missing_segment", lambda: u2a_covered([rel(1.9, 3.1, 3.0, 3.5)], U1_TWO)),
    ("invariant_violation", lambda: u2a_covered([rel(0.0, 2.224, 2.0, 2.5, emitted_at=2.4)])),
    ("failed_status", lambda: u2a_covered([rel(0.0, 2.224, 2.0, 2.5, status="lost")])),
    ("missed", lambda: u2a_covered([])),
    ("merged", lambda: u2a_merged_pair()[0]),
])
def test_u2a_unit_with_damage_is_not_covered(name, build):
    assert build()["ok_covered"] is False


def test_u2a_merged_unit_stays_ok_but_is_neither_covered_nor_intact():
    pair = u2a_merged_pair()
    assert all(o["status"] == "ok" and o["merged"] for o in pair)
    integrity = bench.summarize_outcomes(pair, [], [], 60.0)["integrity"]
    assert integrity["ok"] == 2 and integrity["ok_merged"] == 2 and integrity["merged_units"] == 2
    assert integrity["ok_covered"] == 0 and integrity["ok_intact"] == 0


def u2a_integrity_units():
    return u1_integrity_outcomes() + u2a_merged_pair()


def test_u2a_integrity_ok_covered_keeps_early_units_and_drops_the_damaged_and_merged():
    integrity = bench.summarize_outcomes(u2a_integrity_units(), [], [], 60.0)["integrity"]
    assert integrity["units"] == 11
    assert integrity["ok_covered"] == 3                       # intact, intact_slow, vad_early
    assert integrity["ok_covered_rate"] == pytest.approx(3 / 11)
    assert integrity["under_1s_covered_rate"] == pytest.approx(2 / 11)


def test_u2a_integrity_ok_intact_no_longer_counts_merged_units():
    integrity = bench.summarize_outcomes(u2a_integrity_units(), [], [], 60.0)["integrity"]
    assert integrity["ok_intact"] == 2
    assert integrity["ok_intact_rate"] == pytest.approx(2 / 11)
    assert integrity["under_1s_intact_rate"] == pytest.approx(1 / 11)


def test_u2a_merged_units_are_counted_separately_in_integrity():
    integrity = bench.summarize_outcomes(u2a_integrity_units(), [], [], 60.0)["integrity"]
    assert (integrity["merged_units"], integrity["ok_merged"]) == (2, 2)


def test_u2a_existing_keys_keep_their_values_with_merged_units():
    summary = bench.summarize_outcomes(u2a_merged_pair(), [], [], 60.0)
    assert summary["status_counts"]["ok"] == 2 and summary["merged_units"] == 2
    assert summary["under_1s_rate"] == pytest.approx(0.5)               # m2 only
    assert summary["under_1s_success_rate"] is None                     # merged units are not "normal"


def test_u2a_i2_and_i3_violations_keep_status_ok_and_are_not_covered():
    for o, name in ((u2a_unit("a", emitted_gap=0.1), "wall_before_stream"),
                    (u2a_unit("b", ready_back=0.1), "result_before_release")):
        assert o["status"] == "ok" and o["invariant_violations"] == [name]
        assert o["ok_covered"] is False


# ---- 3. judgment: structure and run validity ----
def test_u2a_judgment_block_has_definition_target_and_scope_note():
    j = u2a_judgment([u2a_unit("a"), u2a_unit("b")])
    assert isinstance(j["definition"], str) and j["definition"]
    assert j["target_vad_wait_stream_s"] == pytest.approx(0.35)
    assert "U2b" in j["scope_note"]
    assert set(j["run_validity"]) >= {"truth_complete", "stream_valid", "wall_valid", "reasons"}
    assert set(j["vad_wait_stream"]) >= {"official", "non_early", "vad_judged_mean", "pass", "units",
                                         "release_before_truth_unresolved", "measurement_error_units",
                                         "missed_or_lost"}
    assert set(j["wall"]) >= {"valid", "vad_wait_wall_mean", "end_to_result_mean", "under_1s_covered_rate",
                              "record_only"}
    assert set(j["false_split_i"]) >= {"independent_groups", "split_groups", "rate", "upper95", "target",
                                       "min_groups_for_zero_events", "verdict"}


def test_u2a_summarize_passes_no_truth_units_to_the_judgment():
    summary = bench.summarize([], [], measurement=u2a_measurement([u2a_unit("a")], no_truth=2))
    validity = summary["judgment"]["run_validity"]
    assert validity["truth_complete"] is False
    assert validity["stream_valid"] is False and validity["wall_valid"] is False


def test_u2a_clean_run_is_valid_without_reasons():
    validity = u2a_judgment([u2a_unit("a"), u2a_unit("b")])["run_validity"]
    assert validity["truth_complete"] is True and validity["stream_valid"] is True
    assert validity["wall_valid"] is True and validity["reasons"] == []


def test_u2a_i1_violation_invalidates_stream_and_wall():
    o = u2a_unit("bad", wait=-0.1)                              # released before the VAD-judged end
    assert o["invariant_violations"] == ["vad_judged_negative"]
    validity = u2a_judgment([o, u2a_unit("a")])["run_validity"]
    assert validity["stream_valid"] is False and validity["wall_valid"] is False
    assert validity["reasons"]


def test_u2a_i2_violation_invalidates_only_the_wall_clock():
    validity = u2a_judgment([u2a_unit("x", emitted_gap=0.1), u2a_unit("a")])["run_validity"]
    assert validity["stream_valid"] is True and validity["wall_valid"] is False
    assert validity["reasons"]


def test_u2a_i3_violation_invalidates_only_the_wall_clock():
    validity = u2a_judgment([u2a_unit("x", ready_back=0.1), u2a_unit("a")])["run_validity"]
    assert validity["stream_valid"] is True and validity["wall_valid"] is False


def test_u2a_violation_in_a_measurement_error_unit_still_counts_for_the_gate():
    o = u2a_unit("x", emitted_gap=0.5)                          # wall delay negative -> measurement_error
    assert o["status"] == "measurement_error" and o["invariant_violations"] == ["wall_before_stream"]
    validity = u2a_judgment([o, u2a_unit("a")])["run_validity"]
    assert validity["stream_valid"] is True and validity["wall_valid"] is False


def test_u2a_missing_truth_invalidates_both_without_raising():
    validity = u2a_judgment([u2a_unit("a")], no_truth_units=3)["run_validity"]
    assert validity["truth_complete"] is False
    assert validity["stream_valid"] is False and validity["wall_valid"] is False
    assert validity["reasons"]


# ---- 3. judgment: official / non_early populations and pass ----
def test_u2a_official_is_the_mean_of_item_medians_without_forced_units():
    units = [u2a_unit("a", repeat=r, wait=w) for r, w in enumerate((0.2, 0.3, 0.7))]     # median 0.3
    units += [u2a_unit("b", wait=0.5), u2a_forced_unit("f", 5.0)]
    assert units[-1]["forced"] is True
    official = u2a_official(units)
    assert official["count"] == 2
    assert official["mean"] == pytest.approx(0.4)


def test_u2a_non_early_leaves_early_units_out_of_the_official_population_only():
    units = [u2a_unit("a", wait=0.30), u2a_unit("b", wait=0.34),
             u2a_unit("c", wait=0.20, early=True), u2a_unit("d", wait=0.50, early=True)]
    assert [o["vad_end_early"] for o in units] == [False, False, True, True]
    j = u2a_judgment(units)["vad_wait_stream"]
    assert j["official"]["count"] == 4 and j["official"]["mean"] == pytest.approx(0.335)
    assert j["non_early"]["count"] == 2 and j["non_early"]["mean"] == pytest.approx(0.32)
    assert j["vad_judged_mean"] == pytest.approx((0.30 + 0.34 + 0.5 + 0.8) / 4)
    assert j["pass"] is True


def test_u2a_early_releases_cannot_make_the_target_pass():
    units = [u2a_unit("a", wait=0.5), u2a_unit("b", wait=0.5),
             u2a_unit("c", wait=0.05, early=True), u2a_unit("d", wait=0.05, early=True)]
    j = u2a_judgment(units)["vad_wait_stream"]
    assert j["official"]["mean"] == pytest.approx(0.275) and j["non_early"]["mean"] == pytest.approx(0.5)
    assert j["pass"] is False


def test_u2a_pass_is_true_only_when_both_means_meet_the_target():
    units = [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3),
             u2a_unit("c", wait=0.1, early=True), u2a_unit("d", wait=0.2, early=True)]
    assert u2a_judgment(units)["vad_wait_stream"]["pass"] is True


def test_u2a_pass_is_false_when_the_official_mean_is_over_the_target_even_if_all_units_are_early():
    units = [u2a_unit("a", wait=0.5, early=True), u2a_unit("b", wait=0.6, early=True)]
    j = u2a_judgment(units)["vad_wait_stream"]
    assert j["non_early"]["count"] == 0 and j["pass"] is False


def test_u2a_pass_is_none_when_every_unit_is_early_and_the_official_mean_is_good():
    units = [u2a_unit("a", wait=0.1, early=True), u2a_unit("b", wait=0.2, early=True)]
    j = u2a_judgment(units)["vad_wait_stream"]
    assert j["official"]["mean"] == pytest.approx(0.15) and j["pass"] is None


def test_u2a_pass_is_none_without_any_official_unit():
    j = u2a_judgment([u2a_missed_unit()])["vad_wait_stream"]
    assert j["official"]["count"] == 0 and j["pass"] is None


def test_u2a_pass_is_none_when_the_stream_gate_fails():
    units = [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.2), u2a_unit("bad", wait=-0.1)]
    assert u2a_judgment(units)["vad_wait_stream"]["pass"] is None


def test_u2a_pass_does_not_depend_on_the_wall_gate():
    units = [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.2, emitted_gap=0.1)]
    j = u2a_judgment(units)
    assert j["run_validity"]["wall_valid"] is False and j["vad_wait_stream"]["pass"] is True


def test_u2a_unit_counters_do_not_hide_failed_and_early_released_units():
    unresolved = u2a_unit("u", wait=-0.1, speech_end=1.5)
    assert unresolved["error_cause"] == "release_before_truth_unresolved"
    lost = match([truth("l", [(0.0, 2.0)])], [rel(0.0, 2.224, 2.0, 2.5, status="lost")])[0][0]
    j = u2a_judgment([unresolved, lost, u2a_missed_unit(), u2a_unit("a")])["vad_wait_stream"]
    assert (j["units"], j["release_before_truth_unresolved"], j["measurement_error_units"]) == (4, 1, 1)
    assert j["missed_or_lost"] == 2
    assert j["official"]["count"] == 1


# ---- 3. judgment: group bootstrap CI of the mean ----
def test_u2a_ci_contains_the_point_estimate_and_is_deterministic():
    units = [u2a_unit(c, wait=w) for c, w in zip("abcd", (0.2, 0.3, 0.5, 0.4))]
    official = u2a_official(units)
    lo, hi = official["ci95_mean"]
    assert official["ci_groups"] == 4 and official["ci_degenerate"] is False
    assert lo <= official["mean"] <= hi
    assert u2a_official(units)["ci95_mean"] == official["ci95_mean"]


def test_u2a_ci_resamples_groups_so_grouped_items_widen_it():
    waits = (0.2, 0.2, 0.2, 0.6, 0.6, 0.6)
    separate = [u2a_unit(f"i{k}", wait=w) for k, w in enumerate(waits)]
    grouped = [u2a_unit(f"i{k}", group="g1" if k < 3 else "g2", wait=w) for k, w in enumerate(waits)]
    a, b = u2a_official(separate), u2a_official(grouped)
    assert a["ci_groups"] == 6 and b["ci_groups"] == 2
    assert a["mean"] == pytest.approx(b["mean"])
    assert (b["ci95_mean"][1] - b["ci95_mean"][0]) > (a["ci95_mean"][1] - a["ci95_mean"][0])


def test_u2a_ci_is_degenerate_with_a_single_group():
    official = u2a_official([u2a_unit("a", group="g", wait=0.2), u2a_unit("b", group="g", wait=0.4)])
    assert official["ci_groups"] == 1 and official["ci95_mean"] is None and official["ci_degenerate"] is True
    assert official["mean"] == pytest.approx(0.3)


def test_u2a_ci_exists_for_two_groups():
    official = u2a_official([u2a_unit("a", group="g1", wait=0.2), u2a_unit("b", group="g2", wait=0.4)])
    assert official["ci_groups"] == 2 and official["ci_degenerate"] is False and official["ci95_mean"]


# ---- 3. judgment: wall block (record only) ----
def test_u2a_wall_block_reports_means_only_when_the_wall_clock_is_valid():
    wall = u2a_judgment([u2a_unit("a", wait=0.3), u2a_unit("b", wait=0.4)])["wall"]
    assert wall["valid"] is True and wall["record_only"] is True
    assert wall["vad_wait_wall_mean"] == pytest.approx(0.35)
    assert wall["end_to_result_mean"] == pytest.approx(0.65)
    assert wall["under_1s_covered_rate"] == pytest.approx(1.0)


def test_u2a_wall_block_hides_means_when_the_wall_clock_is_invalid():
    wall = u2a_judgment([u2a_unit("a", wait=0.3, emitted_gap=0.1), u2a_unit("b", wait=0.4)])["wall"]
    assert wall["valid"] is False and wall["record_only"] is True
    assert wall["vad_wait_wall_mean"] is None and wall["end_to_result_mean"] is None


# ---- 3. judgment: false split (category i) on independent groups ----
def test_u2a_pause_gaps_carry_the_group_of_the_truth_item():
    gaps = match([truth("a", [(0.0, 2.0), (2.3, 3.0)], group="g1")], [rel(0.0, 3.224, 3.0, 3.5)])[1]
    assert gaps[0]["group"] == "g1"
    gaps = match([truth("a", [(0.0, 2.0), (2.3, 3.0)])], [rel(0.0, 3.224, 3.0, 3.5)])[1]
    assert gaps[0]["group"] == "a"


def u2a_false_split(gaps):
    return u2a_judgment([u2a_unit("a")], gaps=gaps)["false_split_i"]


def test_u2a_repeats_and_variants_of_one_group_are_one_independent_sample():
    gaps = [u2a_gap("g1", False, item="i1", repeat=0), u2a_gap("g1", True, item="i1", repeat=1),
            u2a_gap("g1", False, item="i1", repeat=2), u2a_gap("g1", False, item="i1b", repeat=0)]
    gaps += [u2a_gap("g2", False, repeat=r) for r in range(3)]
    alone = u2a_gap("x", False)
    del alone["group"]                                         # no group key: the item is the group
    fs = u2a_false_split(gaps + [alone])
    assert (fs["independent_groups"], fs["split_groups"]) == (3, 1)
    assert fs["rate"] == pytest.approx(1 / 3)


def test_u2a_other_gap_categories_are_not_part_of_the_false_split_sample():
    fs = u2a_false_split([u2a_gap("g1", True, category="guard"), u2a_gap("g2", True, category="ii")])
    assert fs["independent_groups"] == 0 and fs["verdict"] == "no_data"


def test_u2a_false_split_constants():
    fs = u2a_false_split([u2a_gap("g1", False)])
    assert fs["target"] == pytest.approx(0.05) and fs["min_groups_for_zero_events"] == 59


def test_u2a_false_split_passes_with_59_clean_groups_but_not_with_58():
    fs59 = u2a_false_split([u2a_gap(f"g{k}", False) for k in range(59)])
    assert fs59["upper95"] <= 0.05 and fs59["verdict"] == "pass"
    fs58 = u2a_false_split([u2a_gap(f"g{k}", False) for k in range(58)])
    assert fs58["upper95"] > 0.05 and fs58["verdict"] == "inconclusive"


def test_u2a_many_repeats_of_one_group_do_not_make_a_passing_sample():
    fs = u2a_false_split([u2a_gap("g1", False, repeat=r) for r in range(59)])
    assert fs["independent_groups"] == 1 and fs["verdict"] == "inconclusive"


def test_u2a_false_split_fails_when_the_observed_rate_is_above_the_target():
    gaps = [u2a_gap(f"g{k}", k < 3) for k in range(10)]
    fs = u2a_false_split(gaps)
    assert (fs["split_groups"], fs["independent_groups"]) == (3, 10)
    assert fs["verdict"] == "fail"


def test_u2a_false_split_with_few_clean_groups_is_inconclusive():
    fs = u2a_false_split([u2a_gap(f"g{k}", False) for k in range(10)])
    assert fs["rate"] == 0 and fs["verdict"] == "inconclusive"


def test_u2a_split_keys_keep_their_values():
    summary = bench.summarize_outcomes([u2a_unit("a")], [u2a_gap("g1", True), u2a_gap("g2", False)], [], 60.0)
    assert summary["split"]["i"]["gaps"] == 2 and summary["split"]["i"]["splits"] == 1
    assert summary["split"]["i"]["rate"] == pytest.approx(0.5)


# ---- binomial_upper_95 (one-sided Clopper-Pearson) ----
def u2a_binomial_cdf(k, n, p):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))


@pytest.mark.parametrize("k, n", [(1, 20), (3, 10), (2, 100), (5, 40), (1, 100)])
def test_u2a_binomial_upper_95_solves_the_exact_binomial_definition(k, n):
    p = need(bench, "binomial_upper_95")(k, n)
    assert u2a_binomial_cdf(k, n, p) == pytest.approx(0.05, abs=1e-5)


@pytest.mark.parametrize("n", [1, 10, 58, 59, 200])
def test_u2a_binomial_upper_95_without_events_has_a_closed_form(n):
    assert need(bench, "binomial_upper_95")(0, n) == pytest.approx(1 - 0.05 ** (1 / n), abs=1e-6)


def test_u2a_binomial_upper_95_threshold_is_59_samples_without_events():
    upper = need(bench, "binomial_upper_95")
    assert upper(0, 59) <= 0.05 < upper(0, 58)


def test_u2a_binomial_upper_95_is_one_when_every_sample_has_an_event():
    assert need(bench, "binomial_upper_95")(7, 7) == pytest.approx(1.0)


# ---- 4. stream WER ----
U2A_WAV_ITEMS = [{"id": "a", "wav": "a.wav", "reference": "one two three"},
                 {"id": "b", "wav": "b.wav", "reference": "four five"}]


def u2a_record(item, start, text, repeat=0):
    return {"item": item, "repeat": repeat, "start": start, "end": start + 1.0, "status": "ok", "en": text}


def u2a_stream_wer(records, items_=None, repeat=None):
    summary = bench.summarize(U2A_WAV_ITEMS if items_ is None else items_, records,
                              measurement=u2a_measurement([u2a_unit("a")]), repeat=repeat)
    return summary["stream_wer"]


def test_u2a_stream_wer_is_zero_for_a_perfect_stream():
    swer = u2a_stream_wer([u2a_record("a", 0.0, "one two three"), u2a_record("b", 10.0, "four five")])
    assert (swer["errors"], swer["reference_words"], swer["repeats"]) == (0, 5, 1)
    assert swer["value"] == 0


def test_u2a_stream_wer_counts_a_missing_item_as_deletions():
    swer = u2a_stream_wer([u2a_record("a", 0.0, "one two three")])
    assert swer["errors"] == 2 and swer["value"] == pytest.approx(0.4)


def test_u2a_stream_wer_counts_a_duplicated_text_as_insertions():
    swer = u2a_stream_wer([u2a_record("a", 0.0, "one two three"), u2a_record("a", 5.0, "one two three"),
                           u2a_record("b", 10.0, "four five")])
    assert swer["errors"] == 3 and swer["value"] == pytest.approx(3 / 5)


def test_u2a_stream_wer_does_not_penalize_a_merged_utterance_but_per_item_wer_keeps_its_value():
    summary = bench.summarize(U2A_WAV_ITEMS, [u2a_record("a", 0.0, "one two three four five")],
                              measurement=u2a_measurement([u2a_unit("a")]))
    assert summary["stream_wer"]["errors"] == 0 and summary["stream_wer"]["value"] == 0
    assert (summary["wer"]["errors"], summary["wer"]["reference_words"]) == (4, 5)    # a: 2 insertions, b: 2 deletions


def test_u2a_stream_wer_orders_records_by_start_time():
    swer = u2a_stream_wer([u2a_record("b", 10.0, "four five"), u2a_record("a", 0.0, "one two three")])
    assert swer["errors"] == 0


def test_u2a_stream_wer_detects_a_wrong_order():
    swer = u2a_stream_wer([u2a_record("a", 20.0, "one two three"), u2a_record("b", 10.0, "four five")])
    assert swer["errors"] > 0


def test_u2a_stream_wer_ignores_the_reference_of_text_only_items():
    items_ = U2A_WAV_ITEMS + [{"id": "t", "text": "Bye bye.", "reference": "zzz yyy xxx"}]
    swer = u2a_stream_wer([u2a_record("a", 0.0, "one two three"), u2a_record("b", 10.0, "four five")], items_)
    assert swer["errors"] == 0 and swer["reference_words"] == 5


def test_u2a_stream_wer_uses_every_repeat_when_repeat_is_given():
    records = [u2a_record("a", 0.0, "one two three"), u2a_record("b", 10.0, "four five")]
    swer = u2a_stream_wer(records, repeat=2)                  # repeat 1 produced nothing at all
    assert (swer["errors"], swer["reference_words"], swer["repeats"]) == (5, 10, 2)


def test_u2a_stream_wer_pairs_each_repeat_with_its_own_records():
    records = [u2a_record("a", 0.0, "one two three", 0), u2a_record("b", 10.0, "four five", 0),
               u2a_record("a", 0.0, "one two three", 1), u2a_record("b", 10.0, "four", 1)]
    swer = u2a_stream_wer(records)
    assert (swer["errors"], swer["reference_words"], swer["repeats"]) == (1, 10, 2)


def test_u2a_stream_wer_with_a_wav_item_without_reference_is_not_computed_silently():
    items_ = U2A_WAV_ITEMS + [{"id": "c", "wav": "c.wav"}]
    swer = u2a_stream_wer([u2a_record("a", 0.0, "one two three")], items_)
    assert swer["value"] is None and isinstance(swer["reason"], str) and swer["reason"]


def test_u2a_isolated_summary_has_no_stream_wer():
    summary = bench.summarize(U2A_WAV_ITEMS, [u2a_record("a", 0.0, "one two three")])
    assert summary.get("stream_wer") is None


# ---- 5. WER non-inferiority ----
def u2a_wer(value, words=100):
    return {"value": value, "errors": round(value * words), "reference_words": words,
            "unique_reference_words": words}


def test_u2a_wer_non_inferior_passes_exactly_at_the_margin():
    result = need(bench, "wer_non_inferior")(u2a_wer(0.0), u2a_wer(0.01))
    assert result["pass"] is True
    assert result["delta"] == pytest.approx(0.01) and result["reference_words"] == 100


def test_u2a_wer_non_inferior_fails_above_the_margin():
    result = need(bench, "wer_non_inferior")(u2a_wer(0.10), u2a_wer(0.12))
    assert result["pass"] is False and result["delta"] == pytest.approx(0.02)


def test_u2a_wer_non_inferior_passes_when_the_candidate_is_better():
    assert need(bench, "wer_non_inferior")(u2a_wer(0.20), u2a_wer(0.10))["pass"] is True


def test_u2a_wer_non_inferior_uses_the_given_margin():
    non_inferior = need(bench, "wer_non_inferior")
    assert non_inferior(u2a_wer(0.10), u2a_wer(0.12), margin=0.02)["pass"] is True
    assert non_inferior(u2a_wer(0.10), u2a_wer(0.14), margin=0.02)["pass"] is False


def test_u2a_wer_non_inferior_needs_100_reference_words():
    non_inferior = need(bench, "wer_non_inferior")
    for words, expected in ((99, None), (100, True)):
        result = non_inferior(u2a_wer(0.05, words), u2a_wer(0.05, words))
        assert result["pass"] is expected
    assert non_inferior(u2a_wer(0.05, 99), u2a_wer(0.05, 99))["reason"]


def test_u2a_wer_non_inferior_min_words_can_be_changed():
    assert need(bench, "wer_non_inferior")(u2a_wer(0.05, 40), u2a_wer(0.05, 40), min_words=40)["pass"] is True


def test_u2a_wer_non_inferior_is_undetermined_for_different_word_counts():
    result = need(bench, "wer_non_inferior")(u2a_wer(0.05, 100), u2a_wer(0.05, 120))
    assert result["pass"] is None and result["reason"]


@pytest.mark.parametrize("baseline, candidate", [(None, "wer"), ("wer", None), (None, None)])
def test_u2a_wer_non_inferior_is_undetermined_without_a_wer(baseline, candidate):
    pick = lambda v: u2a_wer(0.05) if v == "wer" else None
    result = need(bench, "wer_non_inferior")(pick(baseline), pick(candidate))
    assert result["pass"] is None and result["reason"]


# ---- 6. format_report ----
def u2a_report(items_, outcomes, records=()):
    summary = bench.summarize(items_, list(records), measurement=u2a_measurement(outcomes))
    return {"records": [], "summary": summary, "queues": None,
            "resources": {"cpu_cores": 1.0, "seconds": 3.0, "memory_loaded_mb": 1, "memory_peak_mb": 2}}


def u2a_judgment_text(items_, outcomes):
    text = bench.format_report(u2a_report(items_, outcomes))
    return text.splitlines(), text


def test_u2a_format_report_has_a_separate_judgment_section(items):
    outcomes = [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3), u2a_unit("c", wait=0.1, early=True)]
    lines, text = u2a_judgment_text(items, outcomes)
    assert any(line.startswith("judgment (revision 2") for line in lines)
    for word in ("official", "non_early", "pass", "run_validity", "false_split", "stream_wer", "record only"):
        assert word in text
    assert any("end_to_result (overlay not included)" in line for line in lines)      # v2 lines stay


def test_u2a_format_report_judgment_section_copes_with_missing_values(items):
    lines, text = u2a_judgment_text(items, [u2a_missed_unit()])
    assert any(line.startswith("judgment (revision 2") for line in lines)
    assert "official" in text and "pass" in text


def test_u2a_format_report_still_accepts_summaries_without_the_new_keys(items):
    report = u1_report(items)
    for key in ("measurement_revision", "judgment", "stream_wer"):
        report["summary"].pop(key, None)
    text = bench.format_report(report)
    assert "end_to_result (overlay not included)" in text
    assert "judgment (revision" not in text


# ======================= U2a review findings (RED tests) =======================
def u2a_review_gap(group, split=False, observed=True, **kw):
    return dict(u2a_gap(group, split, **kw), observed=observed)


def u2a_review_fs(gaps, units=None, no_truth=0):
    units = [u2a_unit("a")] if units is None else units
    return bench.summarize_outcomes(units, list(gaps), [], 60.0, no_truth_units=no_truth)["judgment"]["false_split_i"]


# ---- 1. gaps that could not be observed ----
U2A_REVIEW_SEGS = [(0.0, 1.0), (1.2, 2.0)]


def u2a_review_gap_of(releases):
    return match([truth("a", U2A_REVIEW_SEGS)], releases)[1][0]


def test_u2a_review_gap_is_unobserved_without_any_release():
    gap = u2a_review_gap_of([])
    assert gap["observed"] is False and gap["split"] is False


def test_u2a_review_gap_is_unobserved_when_only_one_side_reached_an_ok_release():
    assert u2a_review_gap_of([rel(0.0, 1.1, 1.0, 1.6)])["observed"] is False


def test_u2a_review_gap_is_unobserved_when_the_release_over_the_pause_failed():
    assert u2a_review_gap_of([rel(0.0, 2.224, 2.0, 2.6, status="lost")])["observed"] is False


def test_u2a_review_one_ok_release_across_the_pause_is_observed_without_a_split():
    gap = u2a_review_gap_of([rel(0.0, 2.224, 2.0, 2.6)])
    assert gap["observed"] is True and gap["split"] is False


def test_u2a_review_a_real_pause_split_is_observed():
    gap = u2a_review_gap_of([rel(0.0, 1.224, 1.0, 1.512), rel(1.536, 2.224, 2.0, 2.6)])
    assert gap["observed"] is True and gap["split"] is True


def test_u2a_review_unobserved_groups_are_not_a_false_split_sample():
    truths = [truth(f"g{k}", U2A_REVIEW_SEGS) for k in range(59)]
    outcomes, gaps, _ = match(truths, [])
    fs = bench.summarize_outcomes(outcomes, gaps, [], 60.0)["judgment"]["false_split_i"]
    assert fs["unobserved_groups"] == 59 and fs["independent_groups"] == 0
    assert fs["verdict"] == "no_data"


def test_u2a_review_pass_needs_59_observed_groups_and_no_unobserved_group():
    fs = u2a_review_fs([u2a_review_gap(f"g{k}") for k in range(59)])
    assert fs["verdict"] == "pass" and fs["unobserved_groups"] == 0


def test_u2a_review_an_unobserved_group_blocks_the_pass():
    gaps = [u2a_review_gap(f"g{k}") for k in range(59)] + [u2a_review_gap("lost", observed=False)]
    fs = u2a_review_fs(gaps)
    assert fs["unobserved_groups"] == 1 and fs["independent_groups"] == 59
    assert fs["upper95"] <= 0.05 and fs["verdict"] == "inconclusive"


def test_u2a_review_only_observed_gaps_of_a_mixed_group_are_the_sample():
    gaps = [u2a_review_gap("g1", False), u2a_review_gap("g1", False, observed=False, item="g1b")]
    fs = u2a_review_fs(gaps)
    assert (fs["independent_groups"], fs["split_groups"], fs["unobserved_groups"]) == (1, 0, 0)
    assert fs["unobserved_gaps"] == 1 and fs["verdict"] != "pass"


def test_u2a_review_unobserved_groups_count_only_category_i_groups():
    gaps = [u2a_review_gap("g1", observed=False), u2a_review_gap("g2", observed=False, category="ii")]
    assert u2a_review_fs(gaps)["unobserved_groups"] == 1


# ---- 2. the false split verdict needs a valid stream ----
def u2a_review_clean_groups(n=59):
    return [u2a_review_gap(f"g{k}") for k in range(n)]


def test_u2a_review_verdict_is_invalid_without_complete_truth_but_keeps_the_numbers():
    fs = u2a_review_fs(u2a_review_clean_groups(), no_truth=3)
    assert fs["verdict"] == "invalid"
    assert fs["independent_groups"] == 59 and fs["upper95"] <= 0.05


def test_u2a_review_verdict_is_invalid_after_an_i1_violation():
    fs = u2a_review_fs(u2a_review_clean_groups(), units=[u2a_unit("bad", wait=-0.1)])
    assert fs["verdict"] == "invalid"


def test_u2a_review_i2_violation_alone_does_not_invalidate_the_verdict():
    fs = u2a_review_fs(u2a_review_clean_groups(), units=[u2a_unit("x", emitted_gap=0.1)])
    assert fs["verdict"] == "pass"


# ---- 3. repeats must not inflate the minimum word count ----
def u2a_review_stream_wer(words, repeat):
    reference = " ".join(f"w{k}" for k in range(words))
    items_ = [{"id": "a", "wav": "a.wav", "reference": reference}]
    records = [u2a_record("a", 0.0, reference, r) for r in range(repeat)]
    return bench.summarize(items_, records, measurement=u2a_measurement([u2a_unit("a")]), repeat=repeat)["stream_wer"]


def test_u2a_review_stream_wer_reports_the_reference_words_of_one_repeat():
    swer = u2a_review_stream_wer(20, 5)
    assert swer["reference_words"] == 100 and swer["unique_reference_words"] == 20


def test_u2a_review_five_repeats_of_20_words_are_not_enough_for_non_inferiority():
    swer = u2a_review_stream_wer(20, 5)
    result = need(bench, "wer_non_inferior")(swer, swer)
    assert result["pass"] is None and "fewer" in result["reason"]


def test_u2a_review_unique_words_decide_the_minimum_when_given():
    non_inferior = need(bench, "wer_non_inferior")
    short = {"value": 0.05, "reference_words": 500, "unique_reference_words": 99}
    enough = {"value": 0.05, "reference_words": 500, "unique_reference_words": 100}
    assert non_inferior(short, short)["pass"] is None
    assert non_inferior(enough, enough)["pass"] is True


def test_u2a_review_wer_without_unique_words_is_not_decidable():
    legacy = {"value": 0.05, "errors": 5, "reference_words": 100}
    result = need(bench, "wer_non_inferior")(legacy, legacy)
    assert result["pass"] is None and "unique_reference_words" in result["reason"]


# ---- 4. stronger checks of existing behaviour ----
# Six groups of different size, one of them skewed: resampled medians stay at 0.1, resampled means do not.
U2A_REVIEW_GROUPS = {"g1": [1.5], "g2": [0.1, 0.1], "g3": [0.1, 0.1], "g4": [0.1, 0.1], "g5": [0.1, 0.1],
                     "g6": [0.1, 0.1]}


def test_u2a_review_ci95_mean_is_the_bootstrap_ci_of_the_mean_not_of_the_median():
    units = [u2a_unit(f"{g}-{k}", group=g, wait=w) for g, ws in U2A_REVIEW_GROUPS.items() for k, w in enumerate(ws)]
    official = u2a_official(units)
    assert official["ci_groups"] == 6 and official["mean"] == pytest.approx(2.5 / 11)
    assert official["ci95_mean"] == pytest.approx(bench._bootstrap_ci(U2A_REVIEW_GROUPS, stat=np.mean))
    assert official["ci95_mean"][1] > bench._bootstrap_ci(U2A_REVIEW_GROUPS)[1] + 0.1


def test_u2a_review_bootstrap_ci_statistic_can_be_chosen():
    by_mean = bench._bootstrap_ci(U2A_REVIEW_GROUPS, stat=np.mean)
    by_median = bench._bootstrap_ci(U2A_REVIEW_GROUPS, stat=np.median)
    assert by_median == bench._bootstrap_ci(U2A_REVIEW_GROUPS)           # median stays the default
    assert by_mean != by_median and by_mean[1] > by_median[1]


def test_u2a_review_stream_wer_missing_items_cost_exactly_their_reference_words():
    items_ = [{"id": "a", "wav": "a.wav", "reference": "one two three"},
              {"id": "b", "wav": "b.wav", "reference": "four five six seven"}]
    meas = u2a_measurement([u2a_unit("a")])
    only_a = bench.summarize(items_, [u2a_record("a", 0.0, "one two three")], measurement=meas)["stream_wer"]
    only_b = bench.summarize(items_, [u2a_record("b", 5.0, "four five six seven")], measurement=meas)["stream_wer"]
    assert (only_a["errors"], only_a["reference_words"]) == (4, 7)
    assert (only_b["errors"], only_b["reference_words"]) == (3, 7)


# ======================= U2a performance review (RED tests) =======================
# ---- B1. a split is VAD evidence even when STT failed (observed False) ----
def u2a_perf_three_segment_gaps(second_release_status):
    """Group g: r1 (ok) covers segments 1+2 (gap 1 observed, no split); r2 starts the third segment."""
    releases = [rel(0.0, 2.224, 2.0, 2.512), rel(2.528, 3.224, 3.0, 3.512, status=second_release_status)]
    return match([truth("g", [(0.0, 1.0), (1.2, 2.0), (2.4, 3.0)])], releases)[1]


def u2a_perf_clean_groups(n=58):
    return [u2a_review_gap(f"c{k}") for k in range(n)]


def test_u2a_perf_split_whose_right_side_failed_in_stt_is_still_a_split_gap():
    gaps = u2a_perf_three_segment_gaps("stt_failed")
    assert [(g["observed"], g["split"]) for g in gaps] == [(True, False), (False, True)]


def test_u2a_perf_unobserved_split_counts_as_split_evidence_of_its_group():
    fs = u2a_review_fs(u2a_perf_three_segment_gaps("stt_failed") + u2a_perf_clean_groups())
    assert (fs["independent_groups"], fs["split_groups"]) == (59, 1)
    assert fs["unobserved_gaps"] == 0 and fs["unobserved_groups"] == 0
    assert fs["verdict"] == "inconclusive"                        # 1 of 59: upper95 is above 5%


def test_u2a_perf_unobserved_split_alone_makes_a_split_group():
    fs = u2a_review_fs([u2a_review_gap("g1", True, observed=False)])
    assert (fs["independent_groups"], fs["split_groups"], fs["unobserved_groups"]) == (1, 1, 0)
    assert fs["unobserved_gaps"] == 0


def test_u2a_perf_unobserved_gap_in_an_observed_group_blocks_the_pass():
    gaps = [u2a_review_gap("g", False, item="g1"), u2a_review_gap("g", False, observed=False, item="g2")]
    fs = u2a_review_fs(gaps + u2a_perf_clean_groups())
    assert fs["independent_groups"] == 59 and fs["split_groups"] == 0 and fs["upper95"] <= 0.05
    assert fs["unobserved_gaps"] == 1 and fs["unobserved_groups"] == 0
    assert fs["verdict"] == "inconclusive"


def test_u2a_perf_unobserved_gaps_and_groups_are_counted_for_category_i_only():
    gaps = [u2a_review_gap("g1", observed=False), u2a_review_gap("g2", observed=False),
            u2a_review_gap("g3", observed=False, category="ii"), u2a_review_gap("g4")]
    fs = u2a_review_fs(gaps)
    assert (fs["unobserved_gaps"], fs["unobserved_groups"], fs["independent_groups"]) == (2, 2, 1)


def test_u2a_perf_clean_observed_groups_still_pass():
    fs = u2a_review_fs(u2a_perf_clean_groups(59))
    assert fs["unobserved_gaps"] == 0 and fs["verdict"] == "pass"


# ---- M1. the stream population depends on stream fields only ----
def u2a_perf_wall_negative_unit():
    unit = u2a_unit("x", wait=1.5, emitted_gap=1.6)              # stream delay valid, wall delay negative
    assert unit["status"] == "measurement_error" and unit["vad_wait_stream"] == pytest.approx(1.5)
    assert unit["invariant_violations"] == ["wall_before_stream"]
    return unit


def test_u2a_perf_measurement_error_from_wall_values_stays_in_the_stream_population():
    j = u2a_judgment([u2a_perf_wall_negative_unit(), u2a_unit("a", wait=0.3)])["vad_wait_stream"]
    assert j["official"]["count"] == 2 and j["official"]["mean"] == pytest.approx(0.9)
    assert j["non_early"]["count"] == 2
    assert j["pass"] is False


def test_u2a_perf_wall_based_status_values_do_not_change():
    units = [u2a_perf_wall_negative_unit(), u2a_unit("a", wait=0.3)]
    summary = bench.summarize_outcomes(units, [], [], 60.0)
    assert summary["status_counts"]["ok"] == 1 and summary["status_counts"]["measurement_error"] == 1
    assert summary["outcome_latency"]["vad_wait_stream"]["count"] == 1        # v2 statistic is unchanged


def test_u2a_perf_negative_stream_units_are_counted_and_make_the_verdict_undecidable():
    negative = u2a_unit("u", wait=-0.1, speech_end=1.5)
    assert negative["vad_wait_stream"] == pytest.approx(-0.1)                 # raw value kept
    j = u2a_judgment([u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3), negative])["vad_wait_stream"]
    assert j["negative_stream_units"] == 1
    assert j["official"]["count"] == 2 and j["official"]["mean"] == pytest.approx(0.25)
    assert j["pass"] is None


def test_u2a_perf_negative_stream_unit_also_blocks_a_failing_verdict():
    j = u2a_judgment([u2a_unit("a", wait=0.6), u2a_unit("u", wait=-0.1, speech_end=1.5)])["vad_wait_stream"]
    assert j["negative_stream_units"] == 1 and j["pass"] is None


def test_u2a_perf_no_negative_stream_units_in_a_clean_run():
    j = u2a_judgment([u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)])["vad_wait_stream"]
    assert j["negative_stream_units"] == 0 and j["pass"] is True


def test_u2a_perf_merged_units_stay_out_of_the_stream_population():
    j = u2a_judgment(u2a_merged_pair())["vad_wait_stream"]
    assert j["official"]["count"] == 0


# ---- M2. coverage of the stream population is reported, pass logic is unchanged ----
def test_u2a_perf_population_shares_are_reported():
    units = [u2a_unit("a", wait=0.3), u2a_unit("b", wait=0.2, early=True), u2a_forced_unit("f", 0.3)]
    units += u2a_merged_pair() + [u2a_missed_unit()]
    j = u2a_judgment(units)["vad_wait_stream"]
    assert (j["units"], j["forced_units"], j["merged_units"], j["early_units"]) == (6, 1, 2, 1)
    assert j["official"]["count"] == 2
    assert j["official_share"] == pytest.approx(2 / 6)


def test_u2a_perf_official_share_is_none_without_units():
    assert u2a_judgment([])["vad_wait_stream"]["official_share"] is None


def test_u2a_perf_report_prints_the_population_shares(items):
    text = bench.format_report(u2a_report(items, [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)]))
    assert "official_share" in text


# ---- M3. isolated WER also reports the words of one repeat ----
def u2a_perf_isolated_wer(repeat_arg):
    reference = " ".join(f"w{k}" for k in range(20))
    items_ = [{"id": "a", "wav": "a.wav", "reference": reference}]
    records = [u2a_record("a", 0.0, reference, r) for r in range(5)]
    return bench.summarize(items_, records, repeat=repeat_arg)["wer"]


@pytest.mark.parametrize("repeat_arg", [5, None])
def test_u2a_perf_isolated_wer_reports_unique_reference_words(repeat_arg):
    wer = u2a_perf_isolated_wer(repeat_arg)
    assert wer["reference_words"] == 100 and wer["unique_reference_words"] == 20


def test_u2a_perf_isolated_wer_of_repeated_words_is_not_enough_for_non_inferiority():
    wer = u2a_perf_isolated_wer(5)
    result = need(bench, "wer_non_inferior")(wer, wer)
    assert result["pass"] is None and "fewer" in result["reason"]


def test_u2a_perf_isolated_wer_keeps_its_old_keys_and_values():
    wer = u2a_perf_isolated_wer(5)
    assert (wer["value"], wer["errors"]) == (0, 0)
    assert {"per_item", "first_word_losses", "last_word_losses"} <= set(wer)
    assert len(wer["per_item"]["a"]) == 5


def test_u2a_perf_isolated_unique_words_sum_over_items_of_one_repeat():
    items_ = [{"id": "a", "wav": "a.wav", "reference": "one two three"},
              {"id": "b", "wav": "b.wav", "reference": "four five"}]
    records = [u2a_record("a", 0.0, "one two three", r) for r in range(3)]
    wer = bench.summarize(items_, records, repeat=3)["wer"]
    assert wer["reference_words"] == 15 and wer["unique_reference_words"] == 5


# ---- M4. the scope note must not oversell the judgment ----
def test_u2a_perf_scope_note_names_the_missing_vad_only_path_and_overlay_and_stt_dependence():
    note = u2a_judgment([u2a_unit("a")])["scope_note"]
    assert "VAD-only" in note or "VAD 단독" in note
    assert "end_to_overlay" in note
    assert "STT" in note


# ---- (e) record only marks on every 1 s statistic ----
def test_u2a_perf_under_1s_line_is_marked_record_only(items):
    lines = bench.format_report(u2a_report(items, [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)])).splitlines()
    assert any(line.startswith("under 1s") and "record only" in line for line in lines)


def test_u2a_perf_judgment_wall_line_is_marked_record_only(items):
    lines = bench.format_report(u2a_report(items, [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)])).splitlines()
    assert any("wall" in line and "record only" in line for line in lines)


# ======================= U2a re-review fixes (RED tests) =======================
# ---- 1. observed needs speech, not only padding, on both sides of the pause ----
def u2a_rr_gap_of(releases, pause=0.2):
    return match([truth("a", [(0.0, 1.0), (1.0 + pause, 2.0 + pause)])], list(releases))[1][0]


def test_u2a_rr_padding_into_the_next_segment_does_not_observe_an_undetected_segment():
    gap = u2a_rr_gap_of([rel(0.0, 1.224, 1.0, 1.512)])
    assert gap["observed"] is False and gap["split"] is False


@pytest.mark.parametrize("pause", [0.06, 0.10, 0.15])
def test_u2a_rr_short_pauses_shorter_than_the_padding_are_not_observed_either(pause):
    gap = u2a_rr_gap_of([rel(0.0, 1.224, 1.0, 1.512)], pause)
    assert gap["observed"] is False and gap["split"] is False


def test_u2a_rr_a_real_split_is_observed():
    gap = u2a_rr_gap_of([rel(0.0, 1.224, 1.0, 1.512), rel(1.536, 2.224, 2.0, 2.5)])
    assert gap["observed"] is True and gap["split"] is True


def test_u2a_rr_one_ok_release_across_the_pause_is_observed_without_a_split():
    gap = u2a_rr_gap_of([rel(0.0, 2.424, 2.2, 2.9)])
    assert gap["observed"] is True and gap["split"] is False


def test_u2a_rr_no_release_is_not_observed():
    assert u2a_rr_gap_of([])["observed"] is False


# ---- 2. provisional / not eligible for E1 ----
def test_u2a_rr_judgment_is_never_eligible_for_e1():
    j = u2a_judgment([u2a_unit("a"), u2a_unit("b")])
    assert j["e1_eligible"] is False
    assert isinstance(j["e1_eligible_reason"], str) and "U2b" in j["e1_eligible_reason"]


def u2a_rr_report(items_, outcomes, gaps=(), drop=(), **overrides):
    summary = bench.summarize(items_, [], measurement=u2a_measurement(outcomes, gaps))
    for key in drop:
        summary.pop(key, None)
    summary.update(overrides)
    return {"records": [], "summary": summary, "queues": None,
            "resources": {"cpu_cores": 1.0, "seconds": 3.0, "memory_loaded_mb": 1, "memory_peak_mb": 2}}


def u2a_rr_lines(items_, outcomes, gaps=(), **kw):
    text = bench.format_report(u2a_rr_report(items_, outcomes, gaps, **kw))
    return text.splitlines(), text


def test_u2a_rr_report_prints_the_scope_note_and_marks_the_pass_line_provisional(items):
    lines, text = u2a_rr_lines(items, [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)])
    note = bench.summarize([], [], measurement=u2a_measurement([u2a_unit("a")]))["judgment"]["scope_note"]
    assert note in text
    head = next(line for line in lines if line.startswith("judgment (revision"))
    assert "provisional" in head and "U2b" in head


def test_u2a_rr_one_ok_unit_among_99_missed_is_still_marked_provisional(items):
    outcomes = [u2a_unit("a")] + [u2a_missed_unit(f"m{k}") for k in range(99)]
    lines, _ = u2a_rr_lines(items, outcomes)
    head = next(line for line in lines if line.startswith("judgment (revision"))
    assert "provisional" in head and "U2b" in head


# ---- 3. official_share counts items, not repeats ----
def u2a_rr_missed_repeat(item, repeat):
    return match([truth(item, [(0.0, 2.0)], repeat=repeat)], [])[0][0]


def u2a_rr_share(units):
    return u2a_judgment(units)["vad_wait_stream"]["official_share"]


def test_u2a_rr_official_share_is_one_when_every_item_has_an_official_value_in_every_repeat():
    units = [u2a_unit(i, repeat=r) for i in "ab" for r in range(2)]
    assert u2a_rr_share(units) == pytest.approx(1.0)


def test_u2a_rr_official_share_halves_when_one_item_is_missed_in_every_repeat():
    units = [u2a_unit("a", repeat=r) for r in range(2)] + [u2a_rr_missed_repeat("b", r) for r in range(2)]
    assert u2a_rr_share(units) == pytest.approx(0.5)


def test_u2a_rr_an_item_with_one_ok_repeat_is_in_the_numerator():
    units = [u2a_unit("a", repeat=0), u2a_unit("a", repeat=1), u2a_unit("b", repeat=0),
             u2a_rr_missed_repeat("b", 1)]
    assert u2a_judgment(units)["vad_wait_stream"]["official"]["count"] == 2
    assert u2a_rr_share(units) == pytest.approx(1.0)


def test_u2a_rr_official_share_is_none_without_outcomes():
    assert u2a_rr_share([]) is None


# ---- 4. I1 on every release, not only on the final ok one ----
U2A_RR_TWO = [(0.0, 1.0), (2.0, 3.0)]


def u2a_rr_item_outcome(releases, segments=U2A_RR_TWO):
    return match([truth("a", list(segments))], list(releases))[0][0]


def u2a_rr_gate(outcomes, triggers=()):
    return bench.summarize_outcomes(list(outcomes), [], list(triggers), 60.0)["judgment"]["run_validity"]


def u2a_rr_assert_stream_invalid_but_unit_untouched(outcome, units):
    assert outcome["release_i1_violations"] == 1
    assert outcome["invariant_violations"] == [] and outcome["status"] != "measurement_error"
    validity = u2a_rr_gate(units)
    assert validity["stream_valid"] is False and validity["wall_valid"] is False and validity["reasons"]


def test_u2a_rr_i1_in_a_failed_fragment_invalidates_the_run_but_not_the_unit():
    o = u2a_rr_item_outcome([rel(0.0, 1.1, 1.0, 0.9, status="lost"), rel(1.9, 3.1, 3.0, 3.5)])
    assert o["status"] == "ok" and o["fragment_failures"] == {"lost": 1}
    u2a_rr_assert_stream_invalid_but_unit_untouched(o, [o])


def test_u2a_rr_i1_in_a_forced_release_invalidates_the_run():
    o = u2a_rr_item_outcome([rel(0.0, 1.0, 1.0, 0.9, forced=True), rel(1.0, 2.224, 2.0, 2.512)], [(0.0, 2.0)])
    assert o["forced"] is True and o["status"] == "ok"
    u2a_rr_assert_stream_invalid_but_unit_untouched(o, [o])


def test_u2a_rr_i1_in_a_failed_final_release_invalidates_the_run():
    o = u2a_rr_item_outcome([rel(0.0, 2.224, 2.0, 1.9, status="stt_failed")], [(0.0, 2.0)])
    assert o["status"] == "stt_failed"
    u2a_rr_assert_stream_invalid_but_unit_untouched(o, [o])


def test_u2a_rr_i1_in_a_false_trigger_invalidates_the_run():
    outcomes, _, triggers = match([truth()], [rel(), rel(5.0, 5.5, 5.4, 5.2)])
    assert len(triggers) == 1 and outcomes[0]["release_i1_violations"] == 0
    validity = u2a_rr_gate(outcomes, triggers)
    assert validity["stream_valid"] is False and validity["wall_valid"] is False and validity["reasons"]


def test_u2a_rr_clean_releases_keep_the_run_valid():
    outcomes, _, triggers = match([truth()], [rel(), rel(5.0, 5.5, 5.4, 5.6)])
    assert outcomes[0]["release_i1_violations"] == 0
    assert u2a_rr_gate(outcomes, triggers)["stream_valid"] is True


def test_u2a_rr_float_noise_is_not_an_i1_violation():
    o = u2a_rr_item_outcome([rel(0.0, 1.1, 1.0, 1.0 - 1e-9)], [(0.0, 1.0)])
    assert o["release_i1_violations"] == 0


def test_u2a_rr_final_ok_release_with_i1_is_counted_once_and_keeps_its_old_fields():
    o = u2a_unit("bad", wait=-0.1)
    assert o["release_i1_violations"] == 1
    assert o["invariant_violations"] == ["vad_judged_negative"] and o["status"] == "measurement_error"


# ---- 5. the 350 ms comparison tolerates float noise ----
def u2a_rr_pass(waits, early=()):
    units = [u2a_unit(f"n{k}", wait=w) for k, w in enumerate(waits)]
    units += [u2a_unit(f"e{k}", wait=w, early=True) for k, w in enumerate(early)]
    return u2a_judgment(units)["vad_wait_stream"]["pass"]


def test_u2a_rr_two_units_at_exactly_350_ms_pass_despite_float_noise():
    assert u2a_rr_pass([0.35, 0.35]) is True


def test_u2a_rr_mean_of_300_and_400_ms_passes():
    assert u2a_rr_pass([0.3, 0.4]) is True


def test_u2a_rr_non_early_mean_also_tolerates_float_noise():
    assert u2a_rr_pass([0.35], early=[0.35]) is True


def test_u2a_rr_mean_within_the_epsilon_still_passes_and_beyond_it_fails():
    assert u2a_rr_pass([0.3500009, 0.3500009]) is True
    assert u2a_rr_pass([0.3500011, 0.3500011]) is False


# ---- 6. unique_reference_words uses the WER word normalization ----
def u2a_rr_punctuated(repeat):
    items_ = [{"id": "a", "wav": "a.wav", "reference": "one - two"}]
    records = [u2a_record("a", 0.0, "one two", r) for r in range(repeat)]
    return items_, records


def test_u2a_rr_stream_wer_unique_words_ignore_punctuation_tokens():
    items_, records = u2a_rr_punctuated(1)
    swer = bench.summarize(items_, records, measurement=u2a_measurement([u2a_unit("a")]), repeat=1)["stream_wer"]
    assert swer["reference_words"] == 2 and swer["unique_reference_words"] == 2


def test_u2a_rr_isolated_wer_unique_words_ignore_punctuation_tokens():
    items_, records = u2a_rr_punctuated(2)
    wer = bench.summarize(items_, records, repeat=2)["wer"]
    assert wer["reference_words"] == 4 and wer["unique_reference_words"] == 2


# ---- 7. labels: invalid gates, gap-level vs group-level, revision ----
def test_u2a_rr_wall_invalid_is_written_next_to_the_wall_based_one_second_values(items):
    lines, _ = u2a_rr_lines(items, [u2a_unit("a", wait=0.2), u2a_unit("x", emitted_gap=0.1)])
    assert any(line.startswith("under 1s") and "wall invalid" in line for line in lines)
    assert any(line.startswith("integrity:") and "wall invalid" in line for line in lines)


def test_u2a_rr_clean_run_has_no_wall_invalid_label(items):
    _, text = u2a_rr_lines(items, [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)])
    assert "wall invalid" not in text and "stream invalid" not in text


def test_u2a_rr_stream_invalid_is_written_on_the_official_line(items):
    lines, _ = u2a_rr_lines(items, [u2a_unit("a", wait=0.2), u2a_unit("bad", wait=-0.1)])
    assert any("official" in line and "stream invalid" in line for line in lines)


def test_u2a_rr_split_blocks_count_observed_and_unobserved_gaps_without_changing_old_values():
    gaps = [u2a_gap("g1", True), u2a_gap("g2", False), u2a_gap("g3", False, observed=False),
            u2a_gap("g4", True, observed=False), u2a_gap("g5", False, category="ii")]
    split = bench.summarize_outcomes([u2a_unit("a")], gaps, [], 60.0)["split"]
    assert (split["i"]["observed_gaps"], split["i"]["unobserved_gaps"]) == (2, 2)
    assert (split["ii"]["observed_gaps"], split["ii"]["unobserved_gaps"]) == (1, 0)
    assert (split["i"]["gaps"], split["i"]["splits"]) == (4, 2) and split["i"]["rate"] == pytest.approx(0.5)


def test_u2a_rr_false_split_is_labelled_group_level():
    assert u2a_review_fs([u2a_gap("g1", False)])["level"] == "group"


def test_u2a_rr_report_separates_gap_level_and_group_level_rates(items):
    lines, _ = u2a_rr_lines(items, [u2a_unit("a")], [u2a_gap("g1", False)])
    assert any("split" in line and "gap-level" in line for line in lines)
    assert any("false_split" in line and "group-level" in line for line in lines)


def test_u2a_rr_report_prints_the_measurement_revision(items):
    _, text = u2a_rr_lines(items, [u2a_unit("a")])
    assert "measurement_revision 2" in text


@pytest.mark.parametrize("version", [2, 3])
def test_u2a_rr_report_without_a_revision_warns_that_it_is_not_comparable(items, version):
    _, text = u2a_rr_lines(items, [u2a_unit("a")], drop=("measurement_revision",), measurement_version=version)
    assert "measurement_revision none" in text and "not comparable" in text


def test_u2a_rr_v1_report_gets_no_revision_line(items):
    report = {"records": [], "summary": bench.summarize(items, []), "queues": None,
              "resources": {"cpu_cores": 1.0, "seconds": 3.0, "memory_loaded_mb": 1, "memory_peak_mb": 2}}
    assert "measurement_revision" not in bench.format_report(report)


# ---- 8. a gap without `observed` is not a normal observation ----
def test_u2a_rr_gaps_without_the_observed_key_are_not_counted_as_observed():
    gaps = []
    for k in range(59):
        gap = u2a_gap(f"g{k}", False)
        del gap["observed"]
        gaps.append(gap)
    fs = u2a_review_fs(gaps)
    assert fs["unobserved_gaps"] == 59 and fs["verdict"] != "pass"


# ---- 9. raw mean diagnostics when negative delays make the verdict undecidable ----
def u2a_rr_negative():
    return u2a_unit("neg", wait=-0.1, speech_end=1.5)


def test_u2a_rr_raw_mean_is_reported_with_the_negative_unit_and_over_target_is_flagged():
    j = u2a_judgment([u2a_unit("a", wait=0.9), u2a_unit("b", wait=0.8), u2a_rr_negative()])["vad_wait_stream"]
    assert j["pass"] is None
    assert j["raw_mean_incl_negative"] == pytest.approx((0.9 + 0.8 - 0.1) / 3)
    assert j["raw_mean_over_target"] is True
    assert j["official"]["mean"] == pytest.approx(0.85)                # the official population is unchanged


def test_u2a_rr_raw_mean_under_the_target_is_not_flagged():
    j = u2a_judgment([u2a_unit("a", wait=0.3), u2a_unit("b", wait=0.2), u2a_rr_negative()])["vad_wait_stream"]
    assert j["pass"] is None and j["raw_mean_incl_negative"] == pytest.approx(0.4 / 3)
    assert j["raw_mean_over_target"] is False


def test_u2a_rr_raw_mean_equals_the_official_mean_without_negative_units():
    j = u2a_judgment([u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)])["vad_wait_stream"]
    assert j["raw_mean_incl_negative"] == pytest.approx(j["official"]["mean"])
    assert j["raw_mean_over_target"] is False


def test_u2a_rr_raw_mean_is_none_without_any_stream_value():
    j = u2a_judgment([u2a_missed_unit()])["vad_wait_stream"]
    assert j["raw_mean_incl_negative"] is None and j["raw_mean_over_target"] is None


def test_u2a_rr_report_prints_the_raw_mean_when_the_verdict_is_undecidable(items):
    _, text = u2a_rr_lines(items, [u2a_unit("a", wait=0.9), u2a_rr_negative()])
    assert "raw_mean" in text


# ---- guards: old keys and values stay ----
def test_u2a_rr_old_status_and_rate_values_are_unchanged_by_the_new_checks():
    outcomes = u1_integrity_outcomes()
    summary = bench.summarize_outcomes(outcomes, [], [], 60.0)
    assert summary["status_counts"]["ok"] == 7 and summary["status_counts"]["measurement_error"] == 1
    assert summary["under_1s_rate"] == pytest.approx(6 / 9)
    assert summary["integrity"]["ok_intact"] == 2 and summary["integrity"]["ok_covered"] == 3


# ======================= U2a final review (RED tests) =======================
# ---- 1. pre-roll: a release starts up to `pad` before its speech, so its start proves nothing ----
U2A_PR_PAD = 0.224            # ceil(200 ms / 32 ms) = 7 frames of pre-roll


def u2a_pr_match(releases, pause, **kw):
    truths = [truth("a", [(0.0, 1.0), (1.0 + pause, 2.0)])]
    outcomes, gaps, _ = bench.match_outcomes(truths, list(releases), 0.0, 512, **kw)
    return outcomes[0], gaps[0]


U2A_PR_PAUSES = [0.06, 0.10, 0.15]
U2A_PR_UNDETECTED_FIRST = [rel(0.876, 2.224, 2.0, 2.512)]        # starts inside segment 1 only by pre-roll


@pytest.mark.parametrize("pause", U2A_PR_PAUSES)
def test_u2a_pr_preroll_alone_does_not_reach_an_undetected_first_segment(pause):
    outcome, gap = u2a_pr_match(U2A_PR_UNDETECTED_FIRST, pause, pad_seconds=U2A_PR_PAD)
    assert outcome["status"] == "ok" and outcome["segments_hit"] == 1
    assert outcome["ok_covered"] is False
    assert gap["observed"] is False and gap["split"] is False


@pytest.mark.parametrize("pause", U2A_PR_PAUSES)
def test_u2a_pr_default_pad_keeps_the_old_reach_rule(pause):
    outcome, gap = u2a_pr_match(U2A_PR_UNDETECTED_FIRST, pause)
    assert outcome["segments_hit"] == 2 and gap["observed"] is True


@pytest.mark.parametrize("pause", U2A_PR_PAUSES)
def test_u2a_pr_one_release_over_both_segments_reaches_both(pause):
    outcome, gap = u2a_pr_match([rel(0.0, 2.224, 2.0, 2.6)], pause, pad_seconds=U2A_PR_PAD)
    assert outcome["segments_hit"] == 2 and outcome["ok_covered"] is True
    assert gap["observed"] is True and gap["split"] is False


@pytest.mark.parametrize("pause", U2A_PR_PAUSES)
def test_u2a_pr_real_split_within_the_preroll_is_observed_and_a_split(pause):
    # The second release starts 50 ms before segment 2 (inside the pad): its speech does reach it.
    releases = [rel(0.0, 1.224, 1.0, 1.512), rel(1.0 + pause - 0.05, 2.224, 2.0, 2.6)]
    outcome, gap = u2a_pr_match(releases, pause, pad_seconds=U2A_PR_PAD)
    assert outcome["segments_hit"] == 2
    assert gap["observed"] is True and gap["split"] is True


def test_u2a_pr_run_realtime_passes_the_effective_pad_to_match_outcomes(items, monkeypatch):
    fast_pacing(monkeypatch)
    seen = {}
    original = bench.match_outcomes

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(bench, "match_outcomes", spy)
    bench.run_realtime(items, CFG, probed(["hello team"] * 3), fake_translator()[0], repeat=1,
                       classifier_factory=EnergyClassifier)
    frame = bench.FRAME_SECONDS
    assert seen.get("pad_seconds") == pytest.approx(math.ceil(CFG.vad_pad_ms / (frame * 1000)) * frame)


# ---- 2. why the verdict is not decided, and how the official mean compares with the target ----
def u2a_pr_wait(units, **kw):
    return u2a_judgment(units, **kw)["vad_wait_stream"]


def test_u2a_pr_negative_unit_gives_reason_and_both_over_target_flags():
    j = u2a_pr_wait([u2a_unit("a", wait=0.9), u2a_unit("b", wait=0.8), u2a_rr_negative()])
    assert j["pass"] is None and j["pass_reason"] == "negative_stream_units"
    assert j["official_mean_over_target"] is True and j["raw_mean_over_target"] is True


def test_u2a_pr_official_and_raw_flags_can_differ():
    j = u2a_pr_wait([u2a_unit("a", wait=0.6), u2a_rr_negative()])
    assert j["official"]["mean"] == pytest.approx(0.6) and j["raw_mean_incl_negative"] == pytest.approx(0.25)
    assert j["official_mean_over_target"] is True and j["raw_mean_over_target"] is False


def test_u2a_pr_reason_when_the_gate_is_invalid():
    j = u2a_pr_wait([u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)], no_truth_units=2)
    assert j["pass"] is None and j["pass_reason"] == "gate_invalid"


def test_u2a_pr_reason_without_official_units():
    j = u2a_pr_wait([u2a_missed_unit()])
    assert j["pass"] is None and j["pass_reason"] == "no_data"
    assert j["official_mean_over_target"] is None


def test_u2a_pr_reason_when_only_early_units_exist():
    j = u2a_pr_wait([u2a_unit("a", wait=0.1, early=True), u2a_unit("b", wait=0.2, early=True)])
    assert j["pass"] is None and j["pass_reason"] == "no_non_early"
    assert j["official_mean_over_target"] is False


def test_u2a_pr_reason_when_the_target_is_met_or_missed():
    met = u2a_pr_wait([u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)])
    missed = u2a_pr_wait([u2a_unit("a", wait=0.5), u2a_unit("b", wait=0.6)])
    assert (met["pass"], met["pass_reason"], met["official_mean_over_target"]) == (True, "target_met", False)
    assert (missed["pass"], missed["pass_reason"], missed["official_mean_over_target"]) == (False, "target_missed", True)


def test_u2a_pr_official_mean_over_target_tolerates_float_noise():
    j = u2a_pr_wait([u2a_unit("a", wait=0.35), u2a_unit("b", wait=0.35)])
    assert j["official_mean_over_target"] is False


def test_u2a_pr_report_prints_why_an_undecidable_verdict_is_undecidable(items):
    _, text = u2a_rr_lines(items, [u2a_unit("a", wait=0.9), u2a_rr_negative()])
    assert "pass_reason" in text and "negative_stream_units" in text and "official_mean_over_target" in text


# ---- 3. WER from reports without unique_reference_words cannot be compared ----
@pytest.mark.parametrize("baseline_has, candidate_has", [(False, False), (True, False), (False, True)])
def test_u2a_pr_wer_without_unique_reference_words_is_not_decidable(baseline_has, candidate_has):
    def wer(has):
        out = {"value": 0.05, "errors": 5, "reference_words": 100}
        return dict(out, unique_reference_words=100) if has else out

    result = need(bench, "wer_non_inferior")(wer(baseline_has), wer(candidate_has))
    assert result["pass"] is None and "unique_reference_words" in result["reason"]


def test_u2a_pr_wer_with_unique_reference_words_on_both_sides_is_decided():
    result = need(bench, "wer_non_inferior")(u2a_wer(0.05, 100), u2a_wer(0.05, 100))
    assert result["pass"] is True


# ======================= U2a final release selection (RED tests) =======================
# A release that starts after the truth end and only overlaps it through its pre-roll must not become the
# final release of an item whose real speech was not detected.
U2A_FIN_SEGS = [(0.0, 1.0), (1.1, 2.1)]
U2A_FIN_UNDETECTED = [rel(0.0, 1.224, 1.0, 1.512), rel(2.0, 2.824, 2.6, 3.112)]


def u2a_fin_match(releases, segments, pad=None, item="a", repeat=0):
    kwargs = {} if pad is None else {"pad_seconds": pad}
    return bench.match_outcomes([truth(item, list(segments), repeat=repeat)], list(releases), 0.0, 512, **kwargs)


def u2a_fin_unit(releases, segments, pad=None, item="a", repeat=0):
    return u2a_fin_match(releases, segments, pad, item, repeat)[0][0]


def test_u2a_fin_preroll_only_final_candidate_leaves_the_item_missed():
    o = u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, U2A_PR_PAD)
    assert o["status"] == "missed" and o["vad_wait_stream"] is None and o["vad_end_offset"] is None
    assert o["segments_hit"] == 1 and o["ok_covered"] is False


def test_u2a_fin_hidden_miss_is_flagged_as_rejected_by_pad():
    assert u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, U2A_PR_PAD)["final_rejected_by_pad"] is True


@pytest.mark.parametrize("pad", [None, 0.0])
def test_u2a_fin_default_pad_keeps_every_old_value(pad):
    o = u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, pad)
    assert o["status"] == "ok" and o["segments_hit"] == 2
    assert o["vad_wait_stream"] == pytest.approx(3.112 - 2.1)
    assert o["vad_wait_wall"] == pytest.approx(3.112 - 2.1)
    assert o["vad_wait_vad_judged"] == pytest.approx(3.112 - 2.6)
    assert o["end_to_result"] == pytest.approx(3.112 + 0.3 - 2.1)


def test_u2a_fin_explicit_zero_pad_equals_no_pad_argument():
    assert (u2a_fin_match(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, 0.0)
            == u2a_fin_match(U2A_FIN_UNDETECTED, U2A_FIN_SEGS))


def test_u2a_fin_default_pad_never_rejects_a_final():
    assert u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS)["final_rejected_by_pad"] is False


def test_u2a_fin_spanning_release_is_still_the_final_one():
    o = u2a_fin_unit([rel(0.0, 2.324, 2.1, 2.6)], U2A_FIN_SEGS, U2A_PR_PAD)
    assert o["status"] == "ok" and o["segments_hit"] == 2 and o["vad_wait_stream"] == pytest.approx(0.5)
    assert o["final_rejected_by_pad"] is False


def test_u2a_fin_real_split_keeps_the_second_release_as_final_and_the_split_gap():
    releases = [rel(0.0, 1.224, 1.0, 1.512), rel(1.55, 2.324, 2.1, 2.612)]
    outcomes, gaps, _ = u2a_fin_match(releases, U2A_FIN_SEGS, U2A_PR_PAD)
    assert outcomes[0]["status"] == "ok" and outcomes[0]["vad_wait_stream"] == pytest.approx(0.512)
    assert (gaps[0]["observed"], gaps[0]["split"]) == (True, True)


def test_u2a_fin_real_split_has_no_rejected_final():
    releases = [rel(0.0, 1.224, 1.0, 1.512), rel(1.55, 2.324, 2.1, 2.612)]
    assert u2a_fin_unit(releases, U2A_FIN_SEGS, U2A_PR_PAD)["final_rejected_by_pad"] is False


def test_u2a_fin_item_without_any_final_candidate_is_not_flagged():
    o = u2a_fin_unit([], U2A_FIN_SEGS, U2A_PR_PAD)
    assert o["status"] == "missed" and o["final_rejected_by_pad"] is False


# A last segment shorter than the pad: its release has no pre-roll, the fixed pad rejects it (conservative).
U2A_FIN_SHORT_SEGS = [(0.0, 1.0), (1.1, 1.25)]
U2A_FIN_SHORT = [rel(0.0, 1.224, 1.0, 1.512), rel(1.1, 1.474, 1.25, 1.762)]


def test_u2a_fin_short_last_segment_without_preroll_is_rejected_and_flagged():
    o = u2a_fin_unit(U2A_FIN_SHORT, U2A_FIN_SHORT_SEGS, U2A_PR_PAD)
    assert o["status"] == "missed" and o["final_rejected_by_pad"] is True


def test_u2a_fin_short_last_segment_is_a_normal_final_without_pad():
    o = u2a_fin_unit(U2A_FIN_SHORT, U2A_FIN_SHORT_SEGS)
    assert o["status"] == "ok" and o["final_rejected_by_pad"] is False


@pytest.mark.parametrize("pad", [None, U2A_PR_PAD])
def test_u2a_fin_split_detection_does_not_use_the_pad(pad):
    # The second release of a real split has its pre-roll cut: adding the pad there would hide the split.
    gaps = u2a_fin_match(U2A_FIN_SHORT, U2A_FIN_SHORT_SEGS, pad)[1]
    assert gaps[0]["split"] is True


# ---- effects on the summaries ----
def u2a_fin_units():
    return [u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, U2A_PR_PAD, "hidden"),
            u2a_fin_unit(U2A_FIN_SHORT, U2A_FIN_SHORT_SEGS, U2A_PR_PAD, "short"),
            u2a_fin_unit([rel(0.0, 2.324, 2.1, 2.6)], U2A_FIN_SEGS, U2A_PR_PAD, "normal"),
            u2a_fin_unit([], U2A_FIN_SEGS, U2A_PR_PAD, "none")]


def test_u2a_fin_integrity_counts_the_finals_rejected_by_pad():
    assert bench.summarize_outcomes(u2a_fin_units(), [], [], 60.0)["integrity"]["finals_rejected_by_pad"] == 2


def test_u2a_fin_integrity_counts_units_not_items():
    units = [u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, U2A_PR_PAD, "hidden", repeat=r) for r in range(3)]
    assert bench.summarize_outcomes(units, [], [], 60.0)["integrity"]["finals_rejected_by_pad"] == 3


def test_u2a_fin_hidden_miss_leaves_the_judgment_population_and_counts_as_missed():
    j = u2a_judgment([u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, U2A_PR_PAD)])["vad_wait_stream"]
    assert j["official"]["count"] == 0 and j["missed_or_lost"] == 1


def test_u2a_fin_default_pad_keeps_the_old_judgment_population():
    j = u2a_judgment([u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS)])["vad_wait_stream"]
    assert j["official"]["count"] == 1 and j["missed_or_lost"] == 0


def test_u2a_fin_status_counts_follow_the_pad():
    padded = bench.summarize_outcomes([u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, U2A_PR_PAD)], [], [], 60.0)
    plain = bench.summarize_outcomes([u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS)], [], [], 60.0)
    assert (padded["status_counts"]["missed"], padded["status_counts"]["ok"]) == (1, 0)
    assert (plain["status_counts"]["missed"], plain["status_counts"]["ok"]) == (0, 1)
    assert plain["under_1s_rate"] == 0 and plain["outcome_latency"]["vad_wait_stream"]["count"] == 1


def test_u2a_fin_report_prints_the_rejected_finals(items):
    _, text = u2a_rr_lines(items, u2a_fin_units())
    assert "finals_rejected_by_pad" in text


def test_u2a_fin_report_reads_older_summaries_without_the_key(items):
    report = u2a_rr_report(items, u2a_fin_units())
    report["summary"]["integrity"].pop("finals_rejected_by_pad", None)
    assert "integrity:" in bench.format_report(report)


# ======================= U2a final selection, re-review Major fixes (RED tests) =======================
# A partly rejected candidate list must not silently move the final to an earlier release, and a piece that
# continues a forced split has exactly zero pre-roll (vad.py clears the frames after a forced emit).
U2A_FSW_PARTIAL = [rel(0.0, 1.524, 1.3, 1.812), rel(2.0, 2.824, 2.6, 3.112)]   # r1 start 2.0 >= r0 release 1.812
U2A_FSW_ONE_SEG = [(0.0, 1.7)]
# Realistic only up to the pad: a real split's second release has no pre-roll, but the fixed pad still rejects it.
U2A_FSW_SPLIT = [rel(0.0, 1.224, 1.0, 1.512), rel(1.512, 1.924, 1.7, 2.212)]
U2A_FSW_FLAGS = ("final_changed_by_pad", "final_rejected_by_pad")


def u2a_fsw_forced_pair(next_start=10.0, forced=True, next_end=10.424):
    # r0 is a forced split of a 10 s cut, r1 continues at r0.end_time (VAD rule). Truth ends at 10.2.
    r0 = rel(0.0, 10.0, 10.0, 10.0, forced=forced)
    r1 = rel(next_start, next_end, 10.2, 10.712)
    return [r0, r1]


def test_u2a_fsw_partial_rejection_changes_the_final_and_is_flagged():
    o = u2a_fin_unit(U2A_FSW_PARTIAL, U2A_FIN_SEGS, U2A_PR_PAD)
    assert o["final_changed_by_pad"] is True and o["final_rejected_by_pad"] is False


def test_u2a_fsw_partial_rejection_keeps_the_item_visible_as_measurement_error():
    o = u2a_fin_unit(U2A_FSW_PARTIAL, U2A_FIN_SEGS, U2A_PR_PAD)
    assert o["vad_wait_stream"] == pytest.approx(1.812 - 2.1)      # about -0.288, r0 is the final
    assert o["status"] == "measurement_error" and o["error_cause"] == "release_before_truth_unresolved"


@pytest.mark.parametrize("pad", [None, 0.0])
def test_u2a_fsw_partial_rejection_is_not_flagged_without_pad(pad):
    o = u2a_fin_unit(U2A_FSW_PARTIAL, U2A_FIN_SEGS, pad)
    assert o["final_changed_by_pad"] is False and o["final_rejected_by_pad"] is False
    assert o["status"] == "ok" and o["vad_wait_stream"] == pytest.approx(3.112 - 2.1)


def test_u2a_fsw_single_segment_split_second_release_is_replaced_and_flagged():
    o = u2a_fin_unit(U2A_FSW_SPLIT, U2A_FSW_ONE_SEG, U2A_PR_PAD)
    assert o["final_changed_by_pad"] is True and o["final_rejected_by_pad"] is False
    assert o["vad_wait_stream"] == pytest.approx(1.512 - 1.7)


def test_u2a_fsw_single_segment_split_is_unchanged_without_pad():
    o = u2a_fin_unit(U2A_FSW_SPLIT, U2A_FSW_ONE_SEG)
    assert o["final_changed_by_pad"] is False and o["vad_wait_stream"] == pytest.approx(2.212 - 1.7)


def test_u2a_fsw_all_candidates_rejected_is_rejected_not_changed():
    o = u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, U2A_PR_PAD)
    assert o["final_rejected_by_pad"] is True and o["final_changed_by_pad"] is False


def test_u2a_fsw_spanning_release_sets_neither_flag():
    o = u2a_fin_unit([rel(0.0, 2.324, 2.1, 2.6)], U2A_FIN_SEGS, U2A_PR_PAD)
    assert (o["final_changed_by_pad"], o["final_rejected_by_pad"]) == (False, False)


def test_u2a_fsw_single_unrejected_candidate_sets_neither_flag():
    o = u2a_fin_unit([rel(0.0, 1.224, 1.0, 1.512)], [(0.0, 1.0)], U2A_PR_PAD)
    assert (o["final_changed_by_pad"], o["final_rejected_by_pad"]) == (False, False) and o["status"] == "ok"


def test_u2a_fsw_no_release_sets_neither_flag():
    o = u2a_fin_unit([], U2A_FIN_SEGS, U2A_PR_PAD)
    assert (o["final_changed_by_pad"], o["final_rejected_by_pad"]) == (False, False)


@pytest.mark.parametrize("releases,segments", [
    (U2A_FSW_PARTIAL, U2A_FIN_SEGS), (U2A_FSW_SPLIT, U2A_FSW_ONE_SEG), (U2A_FIN_UNDETECTED, U2A_FIN_SEGS),
    (U2A_FIN_SHORT, U2A_FIN_SHORT_SEGS), ([rel(0.0, 2.324, 2.1, 2.6)], U2A_FIN_SEGS)])
def test_u2a_fsw_the_two_flags_are_never_true_together(releases, segments):
    o = u2a_fin_unit(releases, segments, U2A_PR_PAD)
    assert not (o["final_changed_by_pad"] and o["final_rejected_by_pad"])
    assert o["final_changed_by_pad"] in (True, False)


@pytest.mark.parametrize("releases,segments", [
    (U2A_FSW_PARTIAL, U2A_FIN_SEGS), (U2A_FSW_SPLIT, U2A_FSW_ONE_SEG), (U2A_FIN_UNDETECTED, U2A_FIN_SEGS),
    (U2A_FIN_SHORT, U2A_FIN_SHORT_SEGS)])
def test_u2a_fsw_pad_zero_never_sets_either_flag(releases, segments):
    for pad in (None, 0.0):
        o = u2a_fin_unit(releases, segments, pad)
        assert (o["final_changed_by_pad"], o["final_rejected_by_pad"]) == (False, False)


# ---- forced continuation piece: its own pad is 0 ----
def test_u2a_fsw_piece_after_a_forced_split_stays_the_final():
    o = u2a_fin_unit(u2a_fsw_forced_pair(), [(0.0, 10.2)], U2A_PR_PAD)
    assert (o["final_changed_by_pad"], o["final_rejected_by_pad"]) == (False, False)
    assert o["status"] == "ok" and o["vad_wait_stream"] == pytest.approx(10.712 - 10.2)


def test_u2a_fsw_forced_continuation_does_not_depend_on_release_order():
    o = u2a_fin_unit(list(reversed(u2a_fsw_forced_pair())), [(0.0, 10.2)], U2A_PR_PAD)
    assert o["status"] == "ok" and o["vad_wait_stream"] == pytest.approx(10.712 - 10.2)
    assert o["final_changed_by_pad"] is False


def test_u2a_fsw_forced_continuation_tolerates_float_noise_at_the_boundary():
    o = u2a_fin_unit(u2a_fsw_forced_pair(next_start=10.0 + 5e-7), [(0.0, 10.2)], U2A_PR_PAD)
    assert o["status"] == "ok" and o["final_changed_by_pad"] is False


def test_u2a_fsw_forced_continuation_ignores_the_item_repeat_label():
    # Only the releases passed in decide the continuation; the repeat label of the truth item is irrelevant.
    o = u2a_fin_unit(u2a_fsw_forced_pair(), [(0.0, 10.2)], U2A_PR_PAD, repeat=3)
    assert o["status"] == "ok" and o["final_changed_by_pad"] is False


def test_u2a_fsw_forced_piece_that_is_not_adjacent_gets_the_pad():
    # Gap of 0.05 s between the forced end_time (10.0) and the next start (10.05): not a continuation.
    o = u2a_fin_unit(u2a_fsw_forced_pair(next_start=10.05), [(0.0, 10.2)], U2A_PR_PAD)
    assert o["final_changed_by_pad"] is True and o["final_rejected_by_pad"] is False
    assert o["vad_wait_stream"] == pytest.approx(10.0 - 10.2)


def test_u2a_fsw_adjacent_piece_after_a_non_forced_release_gets_the_pad():
    # r0 is a normal release (release 9.512 <= r1 start) that ends exactly where r1 starts: not a forced split.
    r0 = rel(0.0, 10.0, 9.0, 9.512)
    r1 = rel(10.0, 10.424, 10.2, 10.712)
    o = u2a_fin_unit([r0, r1], [(0.0, 10.2)], U2A_PR_PAD)
    assert o["final_changed_by_pad"] is True
    assert o["vad_wait_stream"] == pytest.approx(9.512 - 10.2)


def test_u2a_fsw_forced_continuation_has_no_effect_without_pad():
    o = u2a_fin_unit(u2a_fsw_forced_pair(), [(0.0, 10.2)])
    assert o["status"] == "ok" and (o["final_changed_by_pad"], o["final_rejected_by_pad"]) == (False, False)


# ---- fragment failures of a rejected release (documents the current behavior) ----
def test_u2a_fsw_rejected_failed_release_counts_as_fragment_failure_and_item_is_missed():
    failed = [rel(0.0, 1.224, 1.0, 1.512), rel(2.0, 2.824, 2.6, 3.112, status="stt_failed")]
    o = u2a_fin_unit(failed, U2A_FIN_SEGS, U2A_PR_PAD)
    assert o["final_rejected_by_pad"] is True and o["status"] == "missed"
    assert o["fragment_failures"] == {"stt_failed": 1}


# ---- integrity and report ----
def u2a_fsw_units(pad=U2A_PR_PAD):
    return [u2a_fin_unit(U2A_FSW_PARTIAL, U2A_FIN_SEGS, pad, "e"),
            u2a_fin_unit(U2A_FSW_SPLIT, U2A_FSW_ONE_SEG, pad, "f"),
            u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, pad, "g"),
            u2a_fin_unit([rel(0.0, 2.324, 2.1, 2.6)], U2A_FIN_SEGS, pad, "h")]


def test_u2a_fsw_integrity_sums_the_changed_finals_separately_from_the_rejected_ones():
    integrity = bench.summarize_outcomes(u2a_fsw_units(), [], [], 60.0)["integrity"]
    assert integrity["finals_changed_by_pad"] == 2 and integrity["finals_rejected_by_pad"] == 1


def test_u2a_fsw_integrity_counts_units_not_items():
    units = [u2a_fin_unit(U2A_FSW_PARTIAL, U2A_FIN_SEGS, U2A_PR_PAD, "e", repeat=r) for r in range(3)]
    assert bench.summarize_outcomes(units, [], [], 60.0)["integrity"]["finals_changed_by_pad"] == 3


def test_u2a_fsw_integrity_is_zero_without_pad():
    integrity = bench.summarize_outcomes(u2a_fsw_units(None), [], [], 60.0)["integrity"]
    assert integrity["finals_changed_by_pad"] == 0 and integrity["finals_rejected_by_pad"] == 0


def test_u2a_fsw_report_prints_the_changed_finals(items):
    _, text = u2a_rr_lines(items, u2a_fsw_units())
    assert "finals_changed_by_pad" in text


def test_u2a_fsw_report_reads_older_summaries_without_either_key(items):
    report = u2a_rr_report(items, u2a_fsw_units())
    for key in ("finals_changed_by_pad", "finals_rejected_by_pad"):
        report["summary"]["integrity"].pop(key, None)
    assert "integrity:" in bench.format_report(report)


# ======================= U2a performance-review Major: a changed final must not favor the verdict =======================
# Input from the review. Synthetic: r1 (start 0.992) begins before r0 releases (1.024), which the real VAD cannot
# do, and r0's end_time 0.704 (STT input) stops far before the truth end 1.01, so stt_input_truncated is True too.
U2A_FX_SEGS = [(0.0, 1.01)]
U2A_FX_RELEASES = [rel(0.0, 0.704, 0.48, 1.024), rel(0.992, 1.4, 1.2, 1.8)]


def u2a_fx_changed(pad=U2A_PR_PAD, item="c", repeat=0):
    return u2a_fin_unit(U2A_FX_RELEASES, U2A_FX_SEGS, pad, item, repeat)


def u2a_fx_wait(units, **kw):
    return u2a_judgment(units, **kw)["vad_wait_stream"]


def test_u2a_fx_the_review_input_gives_a_small_positive_early_ok_unit():
    o = u2a_fx_changed()
    assert o["final_changed_by_pad"] is True and o["status"] == "ok"
    assert o["vad_wait_stream"] == pytest.approx(1.024 - 1.01) and o["vad_end_early"] is True


def test_u2a_fx_the_review_input_without_pad_keeps_the_later_release():
    o = u2a_fx_changed(None)
    assert o["final_changed_by_pad"] is False and o["vad_end_early"] is False
    assert o["vad_wait_stream"] == pytest.approx(1.8 - 1.01)


def test_u2a_fx_changed_unit_makes_the_verdict_undecidable_but_keeps_the_samples():
    j = u2a_fx_wait([u2a_fx_changed(), u2a_unit("n", wait=0.3)])
    assert j["pass"] is None and j["pass_reason"] == "final_changed_by_pad"
    assert j["final_changed_units"] == 1 and j["official"]["count"] == 2


def test_u2a_fx_same_input_without_pad_is_decided_and_counts_no_changed_unit():
    # Contradiction with the task text: the spec expects pass True here, but the unchanged final r1 waits
    # 0.79 s, so the official mean (0.79 + 0.3) / 2 is over the target and the verdict is False/target_missed.
    j = u2a_fx_wait([u2a_fx_changed(None), u2a_unit("n", wait=0.3)])
    assert j["final_changed_units"] == 0
    assert (j["pass"], j["pass_reason"]) == (False, "target_missed")


def test_u2a_fx_changed_units_are_counted_per_unit_not_per_item():
    j = u2a_fx_wait([u2a_fx_changed(repeat=r) for r in range(3)] + [u2a_unit("n", wait=0.3)])
    assert j["final_changed_units"] == 3


def test_u2a_fx_changed_reason_wins_over_negative_stream_units():
    j = u2a_fx_wait([u2a_fx_changed(), u2a_unit("n", wait=0.3), u2a_rr_negative()])
    assert j["negative_stream_units"] >= 1
    assert j["pass"] is None and j["pass_reason"] == "final_changed_by_pad"


def test_u2a_fx_invalid_gate_wins_over_changed_reason():
    j = u2a_fx_wait([u2a_fx_changed(), u2a_unit("n", wait=0.3)], no_truth_units=1)
    assert j["pass"] is None and j["pass_reason"] == "gate_invalid"


def test_u2a_fx_rejected_only_units_leave_the_pass_rule_unchanged():
    rejected = u2a_fin_unit(U2A_FIN_UNDETECTED, U2A_FIN_SEGS, U2A_PR_PAD)
    assert rejected["final_rejected_by_pad"] is True
    j = u2a_fx_wait([rejected, u2a_unit("n", wait=0.3)])
    assert j["final_changed_units"] == 0
    assert (j["pass"], j["pass_reason"]) == (True, "target_met")


def test_u2a_fx_clean_run_has_zero_changed_units_and_keeps_the_pass_rule():
    j = u2a_fx_wait([u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)])
    assert j["final_changed_units"] == 0 and (j["pass"], j["pass_reason"]) == (True, "target_met")


def test_u2a_fx_report_prints_the_changed_reason_and_count(items):
    _, text = u2a_rr_lines(items, [u2a_fx_changed(), u2a_unit("n", wait=0.3)])
    assert "final_changed_by_pad" in text and "final_changed_units" in text


# ---- observed / segments_hit use the same per-release pad as the final selection ----
# r0 is a forced cut at 10.0, r1 continues exactly there (no pre-roll). Truth segments end at 9.9 and 10.2.
U2A_FX_FORCED_SEGS = [(0.0, 9.9), (10.05, 10.2)]


def u2a_fx_forced(next_start=10.0, forced=True, prev=None):
    r0 = prev if prev is not None else rel(0.0, 10.0, 10.0, 10.0, forced=forced)
    return [r0, rel(next_start, 10.424, 10.2, 10.712)]


def u2a_fx_forced_match(releases):
    return u2a_fin_match(releases, U2A_FX_FORCED_SEGS, U2A_PR_PAD)


def test_u2a_fx_forced_continuation_reaches_its_segment_with_pad_zero():
    outcomes, gaps, _ = u2a_fx_forced_match(u2a_fx_forced())
    o = outcomes[0]
    assert o["status"] == "ok" and o["segments_hit"] == 2 and o["ok_covered"] is True
    assert gaps[0]["observed"] is True


def test_u2a_fx_adjacent_piece_after_a_non_forced_release_keeps_the_fixed_pad():
    # r0 is a normal release (release 9.512), so r1 is a new utterance with pre-roll: pad applies.
    outcomes, gaps, _ = u2a_fx_forced_match(u2a_fx_forced(prev=rel(0.0, 10.0, 9.0, 9.512)))
    assert outcomes[0]["segments_hit"] == 1 and gaps[0]["observed"] is False


def test_u2a_fx_misaligned_piece_after_a_forced_release_keeps_the_fixed_pad():
    outcomes, gaps, _ = u2a_fx_forced_match(u2a_fx_forced(next_start=10.05))
    assert outcomes[0]["segments_hit"] == 1 and gaps[0]["observed"] is False


# ---- forced continuation boundaries ----
def test_u2a_fx_two_consecutive_forced_splits_each_pair_gets_pad_zero():
    # Synthetic: 20 s item cut twice by the length limit; every piece starts at the previous end_time.
    releases = [rel(0.0, 10.0, 10.0, 10.0, forced=True), rel(10.0, 20.0, 20.0, 20.0, forced=True),
                rel(20.0, 20.424, 20.2, 20.712)]
    o = u2a_fin_unit(releases, [(0.0, 20.2)], U2A_PR_PAD)
    assert o["status"] == "ok" and o["vad_wait_stream"] == pytest.approx(20.712 - 20.2)
    assert (o["final_changed_by_pad"], o["final_rejected_by_pad"]) == (False, False)


def test_u2a_fx_a_gap_just_outside_epsilon_is_not_a_continuation():
    o = u2a_fin_unit(u2a_fsw_forced_pair(next_start=10.0 + 2e-6), [(0.0, 10.2)], U2A_PR_PAD)
    assert o["final_changed_by_pad"] is True and o["vad_wait_stream"] == pytest.approx(10.0 - 10.2)


def test_u2a_fx_forced_continuation_is_decided_per_repeat_call():
    # run_realtime matches each repeat separately: a forced release of repeat 0 cannot make the lone
    # release of repeat 1 a continuation (it keeps the pad and is rejected).
    first = u2a_fin_unit(u2a_fsw_forced_pair(), [(0.0, 10.2)], U2A_PR_PAD, repeat=0)
    second = u2a_fin_unit([u2a_fsw_forced_pair()[1]], [(0.0, 10.2)], U2A_PR_PAD, repeat=1)
    assert first["status"] == "ok" and first["final_rejected_by_pad"] is False
    assert second["status"] == "missed" and second["final_rejected_by_pad"] is True


# ======================= U2a: a changed final may still prove a missed target (RED tests) =======================
# The changed unit's wait is only too SMALL (the pad picked an earlier release), so a mean that is already
# over the target with it stays over the target without the bias. Synthetic input: see U2A_FX_RELEASES.
def u2a_fy_wait(units, **kw):
    return u2a_judgment(units, **kw)["vad_wait_stream"]


def u2a_fy_summary(units):
    return bench.summarize_outcomes(list(units), [], [], 60.0)


def test_u2a_fy_changed_unit_with_an_official_mean_over_target_stays_undecidable():
    # A changed unit may enter or leave the sample depending on the pad, so target_missed cannot be proven.
    j = u2a_fy_wait([u2a_fx_changed(), u2a_unit("n", wait=0.9)])      # official (0.014 + 0.9) / 2 = 0.457
    assert (j["pass"], j["pass_reason"], j["final_changed_units"]) == (None, "final_changed_by_pad", 1)
    assert j["official"]["count"] == 2


def test_u2a_fy_changed_unit_with_means_under_target_stays_undecidable():
    j = u2a_fy_wait([u2a_fx_changed(), u2a_unit("n", wait=0.3)])
    assert (j["pass"], j["pass_reason"], j["final_changed_units"]) == (None, "final_changed_by_pad", 1)


def test_u2a_fy_non_early_mean_over_target_alone_stays_undecidable():
    # Contradiction with the task text: two normal units at 0.6 make the official mean (0.014+0.6+0.6)/3 = 0.405,
    # over the target. One normal unit gives the intended case: official 0.307 <= 0.35, non_early 0.6 > 0.35.
    j = u2a_fy_wait([u2a_fx_changed(), u2a_unit("n", wait=0.6)])
    assert j["official"]["mean"] <= 0.35 < j["non_early"]["mean"]
    assert (j["pass"], j["pass_reason"]) == (None, "final_changed_by_pad")


def test_u2a_fy_invalid_gate_still_wins_over_a_missed_target():
    j = u2a_fy_wait([u2a_fx_changed(), u2a_unit("n", wait=0.9)], no_truth_units=1)
    assert (j["pass"], j["pass_reason"]) == (None, "gate_invalid")


def test_u2a_fy_negative_unit_keeps_the_changed_reason_even_over_target():
    j = u2a_fy_wait([u2a_fx_changed(), u2a_unit("n", wait=0.9), u2a_rr_negative()])
    assert j["negative_stream_units"] >= 1 and j["official"]["mean"] > 0.35
    assert (j["pass"], j["pass_reason"]) == (None, "final_changed_by_pad")


def test_u2a_fy_without_changed_units_the_plain_target_missed_is_unchanged():
    j = u2a_fy_wait([u2a_unit("a", wait=0.5), u2a_unit("b", wait=0.6)])
    assert (j["pass"], j["pass_reason"], j["final_changed_units"]) == (False, "target_missed", 0)


def test_u2a_fy_report_shows_the_changed_reason_and_keeps_the_plain_false_verdict_output():
    changed = "\n".join(bench._judgment_lines(u2a_fy_summary([u2a_fx_changed(), u2a_unit("n", wait=0.9)])))
    plain = "\n".join(bench._judgment_lines(u2a_fy_summary([u2a_unit("a", wait=0.5), u2a_unit("b", wait=0.6)])))
    assert "pass None" in changed and "pass_reason final_changed_by_pad" in changed
    assert "pass False" in plain and "pass_reason" not in plain


# A changed unit enters or leaves the sample (non_early / official) depending on the pad, so a missed target
# cannot be proven with it present. Synthetic: r1 (release 1.31) ends right at the speech end 1.01, which the
# real VAD (needs 0.512 s of silence after speech) cannot produce; r1 also starts before r0 releases.
U2A_FY_COUNTER_RELEASES = [rel(0.0, 0.704, 0.48, 1.024), rel(0.992, 1.31, 1.01, 1.31)]


def test_u2a_fy_counter_example_without_pad_would_pass_so_the_padded_unit_gives_none():
    changed = u2a_fin_unit(U2A_FY_COUNTER_RELEASES, U2A_FX_SEGS, U2A_PR_PAD, "c")
    plain = u2a_fin_unit(U2A_FY_COUNTER_RELEASES, U2A_FX_SEGS, None, "c")
    assert changed["final_changed_by_pad"] is True and changed["vad_wait_stream"] == pytest.approx(0.014)
    assert changed["vad_end_early"] is True
    j = u2a_fy_wait([changed, u2a_unit("n", wait=0.36)])
    assert j["non_early"]["mean"] == pytest.approx(0.36) and j["official"]["mean"] == pytest.approx(0.187)
    assert (j["pass"], j["pass_reason"]) == (None, "final_changed_by_pad")
    # Without the pad the unit waits 0.30 and is not early: official mean 0.33 meets the target.
    assert u2a_fy_wait([plain, u2a_unit("n", wait=0.36)])["pass"] is True


def test_u2a_fy_counter_example_with_an_empty_changed_release_is_still_none():
    releases = [rel(0.0, 0.704, 0.48, 1.024, status="empty"), U2A_FY_COUNTER_RELEASES[1]]
    changed = u2a_fin_unit(releases, U2A_FX_SEGS, U2A_PR_PAD, "c")
    assert changed["final_changed_by_pad"] is True and changed["status"] == "empty"
    j = u2a_fy_wait([changed, u2a_unit("n", wait=0.36)])
    assert (j["pass"], j["pass_reason"]) == (None, "final_changed_by_pad")


def test_u2a_fy_judgment_lines_read_an_older_judgment_without_final_changed_units():
    summary = u2a_fy_summary([u2a_fx_changed(), u2a_unit("n", wait=0.3)])
    del summary["judgment"]["vad_wait_stream"]["final_changed_units"]
    text = "\n".join(bench._judgment_lines(summary))       # must not raise KeyError
    assert "pass None" in text and "pass_reason" in text


@pytest.mark.parametrize("units", [
    [u2a_unit("a", wait=0.5), u2a_unit("b", wait=0.6)],                 # pass False
    [u2a_unit("a", wait=0.2), u2a_unit("b", wait=0.3)],                 # pass True
    [u2a_fx_changed(), u2a_unit("n", wait=0.3)]])                       # pass None
def test_u2a_fy_judgment_lines_print_the_rejected_finals_for_every_verdict(units):
    lines = bench._judgment_lines(u2a_fy_summary(units))
    assert "finals_rejected" in "\n".join(lines)
