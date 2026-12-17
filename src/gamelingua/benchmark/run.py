"""Reproducible benchmark of VAD -> STT -> translation on local WAV files and fixed sentences.

Usage (from the repository root, PYTHONPATH=src):
    python -m gamelingua.benchmark.run benchmarks/data/manifest.json --repeat 5
    python -m gamelingua.benchmark.run MANIFEST --realtime            # adds VAD / queue waits
    python -m gamelingua.benchmark.run MANIFEST --temperature 0       # no decoding retries
    python -m gamelingua.benchmark.run MANIFEST --config exp.json --label beam5

Manifest (JSON): {"items": [{"id": "a", "wav": "a.wav", "reference": "English words spoken"},
                            {"id": "b", "text": "Bye bye."}]}
    wav  : relative to the manifest folder. `reference` is optional (needed for WER).
    text : translation only (no audio), to examine translation errors on their own.

Default mode runs the stages one after another, so STT and translation never compete for the
CPU. --realtime feeds the audio at real speed through the same threads and queues as live use.
Models must already be on disk (nothing is downloaded). Reports contain the recognized text:
they are written to benchmarks/results/, which git ignores.
"""
import argparse
import inspect
import json
import logging
import math
import os
import platform
import sys
import time
import zlib
from dataclasses import asdict
from pathlib import Path

import numpy as np

from gamelingua.audio.capture_cli import memory_mb
from gamelingua.audio.preprocess import STT_SAMPLE_RATE, AudioError, read_wav, to_stt_format
from gamelingua.audio.vad import FRAME_SECONDS, SileroClassifier, StreamingSegmenter, Utterance
from gamelingua.benchmark.probe import WhisperProbe
from gamelingua.benchmark.wer import edge_errors, word_errors
from gamelingua.config import load_config
from gamelingua.integration.live import ArrivalClock, SilenceGate
from gamelingua.integration.stream import translate_stream
from gamelingua.stt.recognizer import Recognizer, SttError, transcribe_options
from gamelingua.translation.errors import TranslationError
from gamelingua.translation.translator import Translator

TAIL_SECONDS = 1.0     # silence after each file, so the VAD ends the utterance as in live use
METRICS = ("vad_wait", "speech_wait", "stt", "text_wait", "translation", "latency")
LATENCY_NAMES = ("end_to_result", "vad_wait_stream", "vad_wait_wall", "vad_wait_vad_judged")
STATUSES = ("ok", "missed", "lost", "empty", "stt_failed", "translation_failed", "measurement_error")
LATENCY_DEFINITION = (
    "end_to_result = result ready (translation done) - true end of speech, wall clock; overlay "
    "rendering is not included. vad_wait_stream = release stream position - true speech end; "
    "vad_wait_wall = queue put time - ideal arrival of the true speech end; vad_wait_vad_judged = "
    "release stream position - VAD-judged speech end. Truth comes from the clean source, not the VAD.")
FLOAT_EPSILON = 1e-6
# An end counts as early only beyond one VAD frame plus one 10 ms frame of the energy ground truth.
TRUTH_END_TOLERANCE = FRAME_SECONDS + 0.010
# Invariant I2: flush zero-padding (at most one VAD frame) plus 1 ms of clock / sleep jitter.
WALL_BEFORE_STREAM_TOLERANCE = FRAME_SECONDS + 0.001
# A manifest segment may end one output sample after the resampled audio (rounding of the length).
TRUTH_LENGTH_TOLERANCE = 1 / STT_SAMPLE_RATE


def load_manifest(path) -> list:
    path = Path(path)
    data = json.loads(path.read_text("utf-8-sig"))
    items = data.get("items") if isinstance(data, dict) else None
    if not items:
        raise ValueError("manifest needs a non-empty 'items' list")
    seen = set()
    for item in items:
        if not item.get("id") or item["id"] in seen:
            raise ValueError("every item needs a unique 'id'")
        seen.add(item["id"])
        if bool(item.get("wav")) == bool(item.get("text")):
            raise ValueError(f"item '{item['id']}': give exactly one of 'wav' or 'text'")
        if item.get("wav"):
            item["path"] = path.parent / item["wav"]
        if "segments" in item:
            _check_segments(item["id"], item["segments"])
    return items


def _check_segments(item_id, segments) -> None:
    """Truth speech intervals (seconds in the file): numbers, start < end, sorted, no overlap."""
    ok = isinstance(segments, list) and segments
    previous_end = 0.0
    for seg in segments if ok else []:
        start, end = (seg.get("start"), seg.get("end")) if isinstance(seg, dict) else (None, None)
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (start, end)):
            ok = False
        elif not (previous_end <= start < end):
            ok = False
        if not ok:
            break
        previous_end = end
    if not ok:
        raise ValueError(f"item '{item_id}': 'segments' must be a sorted, non-overlapping list of "
                         f"{{'start', 'end'}} seconds with start < end")


def add_noise(audio, snr_db, seed=0, reference_rms=None) -> np.ndarray:
    """White noise at the given signal-to-noise ratio. Same seed -> same noise every run.

    `reference_rms` (e.g. the RMS of the speech only) replaces the RMS of the whole audio.
    """
    rms = reference_rms if reference_rms is not None else (
        float(np.sqrt(np.mean(np.square(audio)))) if len(audio) else 0.0)
    noise = np.random.default_rng(seed).standard_normal(len(audio)) * rms / 10 ** (snr_db / 20)
    return np.clip(audio + noise, -1.0, 1.0).astype(np.float32)


def load_audio(path, snr_db=None, reverse=False) -> np.ndarray:
    audio = to_stt_format(*read_wav(path))
    if reverse:        # unintelligible speech: a repeatable way to trigger decoding retries
        audio = audio[::-1].copy()
    if snr_db is not None:
        audio = add_noise(audio, snr_db)
    return np.concatenate([audio, np.zeros(int(TAIL_SECONDS * STT_SAMPLE_RATE), np.float32)])


def speech_bounds(audio, frame_ms=10, threshold_db=-40.0):
    """(start, end) seconds of the frames within `threshold_db` of the loudest frame, or None.

    Meant for the clean original (before noise). Not a VAD: only used as energy ground truth.
    """
    size = int(STT_SAMPLE_RATE * frame_ms / 1000)
    audio = np.asarray(audio, dtype=np.float64)
    full = len(audio) // size
    rms = list(np.sqrt(np.mean(audio[:full * size].reshape(full, size) ** 2, axis=1))) if full else []
    if len(audio) % size:
        rms.append(float(np.sqrt(np.mean(audio[full * size:] ** 2))))
    peak = max(rms, default=0.0)
    if peak <= 0.0:
        return None
    loud = [i for i, v in enumerate(rms) if v >= peak * 10 ** (threshold_db / 20)]
    return loud[0] * size / STT_SAMPLE_RATE, min((loud[-1] + 1) * size, len(audio)) / STT_SAMPLE_RATE


def truth_segments(item, clean_audio):
    """Ground-truth speech intervals (seconds in the file) and where they came from."""
    if item.get("segments"):
        if item["segments"][-1]["end"] > len(clean_audio) / STT_SAMPLE_RATE + TRUTH_LENGTH_TOLERANCE:
            raise ValueError(f"item '{item['id']}': a segment ends after the end of the wav file")
        return [(s["start"], s["end"]) for s in item["segments"]], "manifest"
    bounds = speech_bounds(clean_audio)
    return ([bounds], "energy") if bounds else ([], "none")


def segment_audio(audio, config, whole_file: bool, classifier_factory) -> list:
    if whole_file:
        return [Utterance(audio, 0.0, len(audio) / STT_SAMPLE_RATE)]
    segmenter = StreamingSegmenter(config, classifier=classifier_factory())
    return segmenter.process(audio) + segmenter.flush()


class ProbedRecognizer:
    """Recognizer that also keeps the decoding diagnostics of every utterance."""

    def __init__(self, recognizer, probe):
        self.recognizer, self.probe = recognizer, probe
        self.diagnostics = {}      # label -> dict

    def load_model(self):
        return self.recognizer.load_model()

    def transcribe_audio(self, audio, label="audio"):
        self.probe.reset()
        wall, cpu = time.perf_counter(), time.process_time()
        try:
            return self.recognizer.transcribe_audio(audio, label=label)
        finally:
            wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
            # Process-wide CPU time: in --realtime mode it includes translation running alongside.
            self.diagnostics[label] = dict(self.probe.summary(), audio_seconds=len(audio) / STT_SAMPLE_RATE,
                                           cpu_cores=cpu / wall if wall else 0.0)


def run_isolated(items, config, recognizer, translator, repeat, whole_file=False,
                 classifier_factory=None, snr_db=None, reverse=False) -> list:
    """One stage at a time. Returns one record per utterance (or per text item) and repeat."""
    classifier_factory = classifier_factory or (lambda: SileroClassifier(config.vad_warmup_frames))
    prepared = [(item, segment_audio(load_audio(item["path"], snr_db, reverse), config, whole_file, classifier_factory)
                 if "path" in item else None) for item in items]
    records = []
    for run in range(repeat):
        for item, utterances in prepared:
            if utterances is None:
                records.append(_translate({"item": item["id"], "repeat": run}, item["text"], translator))
                continue
            if not utterances:
                records.append({"item": item["id"], "repeat": run, "status": "no_speech", "en": ""})
            for utt in utterances:
                label = f"{item['id']}@{utt.start_time:.1f}s"
                record = {"item": item["id"], "repeat": run, "start": utt.start_time, "end": utt.end_time}
                start = time.perf_counter()
                try:
                    text = recognizer.transcribe_audio(utt.audio, label=label).text.strip()
                except SttError as e:
                    record.update(status="stt_failed", en="", error=type(e).__name__)
                    text = ""
                record["stt"] = time.perf_counter() - start
                record["diagnostics"] = recognizer.diagnostics.get(label)
                if text:
                    _translate(record, text, translator)
                else:
                    record.setdefault("status", "empty")
                    record.setdefault("en", "")
                records.append(record)
    return records


def _translate(record, text, translator) -> dict:
    record["en"] = text
    try:
        result = translator.translate(text)
        record.update(status="ok", ko=result.text, translation=result.elapsed_seconds)
    except TranslationError as e:
        record.update(status="translation_failed", error=type(e).__name__)
    return record


def paced_chunks(audio, chunk_samples, arrivals, clock=time.perf_counter, sleep=time.sleep,
                 on_start=None):
    """Yield chunks at the speed of real audio (deadline based, so delays do not add up).

    `on_start(t0)` gets the clock value of stream position 0 (ideal arrival = t0 + stream seconds).
    """
    started = clock()
    if on_start is not None:
        on_start(started)
    for begin in range(0, len(audio), chunk_samples):
        chunk = audio[begin:begin + chunk_samples]
        delay = started + (begin + len(chunk)) / STT_SAMPLE_RATE - clock()
        if delay > 0:
            sleep(delay)
        arrivals.add(len(chunk))
        yield chunk


def _stream_noise_audio(item, clean, segments, snr_db) -> np.ndarray:
    """File + silent tail, with noise over everything (tail too), scaled to the speech RMS."""
    padded = np.concatenate([clean, np.zeros(int(TAIL_SECONDS * STT_SAMPLE_RATE), np.float32)])
    if snr_db is None:
        return padded
    speech = [clean[int(s * STT_SAMPLE_RATE):int(e * STT_SAMPLE_RATE)] for s, e in segments]
    speech = np.concatenate(speech) if speech else clean
    rms = float(np.sqrt(np.mean(np.square(speech)))) if len(speech) else None
    return add_noise(padded, snr_db, seed=zlib.crc32(item["id"].encode("utf-8")), reference_rms=rms)


def _overlap(release, truth) -> float:
    """Seconds of the release that lie inside the truth speech of one item (stream time)."""
    return sum(max(0.0, min(release["end_time"], truth["offset"] + e) - max(release["start_time"], truth["offset"] + s))
               for s, e in truth["segments"])


def match_outcomes(truth_items, releases, t0, effective_min_silence_ms):
    """Compare VAD releases of one stream with the ground truth.

    truth_items: dicts id, group, offset (item start in the stream), segments (file seconds), repeat.
    releases: dicts of one repeat with the release metadata, status and ready_at.
    Returns (outcomes per item, pause gaps, false triggers). Times: release fields are stream
    seconds, emitted_at / ready_at are on the same clock as t0.
    """
    overlaps = [[_overlap(r, t) for t in truth_items] for r in releases]
    false_triggers = [r for r, row in zip(releases, overlaps) if not any(o > 0 for o in row)]
    merged = {i for i, row in enumerate(overlaps) if sum(o > 0 for o in row) >= 2}
    outcomes, gaps = [], []
    for k, t in enumerate(truth_items):
        mine = [i for i, row in enumerate(overlaps) if row[k] > 0]
        last_start, last_end = (t["offset"] + v for v in t["segments"][-1])
        # Final release: speech (not only padding) reaches the last truth segment.
        finals = [i for i in mine if releases[i]["start_time"] < last_end and releases[i]["end_time"] > last_start
                  and (releases[i]["speech_end_time"] or 0.0) > last_start]
        outcome = {"item": t["id"], "group": t.get("group") or t["id"], "repeat": t["repeat"],
                   "status": "missed", "forced": any(releases[i]["forced_split"] for i in mine),
                   "merged": any(i in merged for i in mine),
                   "merge_keys": [[t["repeat"], releases[i]["start_time"]] for i in mine if i in merged],
                   **dict.fromkeys(LATENCY_NAMES),
                   **dict.fromkeys(("vad_end_offset", "stt_end_offset", "vad_end_early", "stt_input_truncated")),
                   "fragment_failures": {}, "segments_total": len(t["segments"]),
                   "segments_hit": _segments_hit(t, [releases[i] for i in mine]),
                   "truth_source": t.get("source"), "invariant_violations": [], "error_cause": None}
        final = max(finals, key=lambda i: releases[i]["start_time"]) if finals else None
        # A failed piece before the final release does not change the status, so count it separately.
        for i in mine:
            status = releases[i]["status"]
            if i != final and status != "ok":
                outcome["fragment_failures"][status] = outcome["fragment_failures"].get(status, 0) + 1
        if final is not None:
            r = releases[final]
            outcome["status"] = r["status"]
            # Signed, unclamped. VAD-judged end and end of the audio given to STT are different things.
            outcome["vad_end_offset"] = r["speech_end_time"] - last_end
            outcome["stt_end_offset"] = r["end_time"] - last_end
            outcome["vad_end_early"] = outcome["vad_end_offset"] < -TRUTH_END_TOLERANCE
            outcome["stt_input_truncated"] = outcome["stt_end_offset"] < -TRUTH_END_TOLERANCE
            if r["status"] == "ok":
                outcome.update(_latencies(r, t0, last_end))
                if any(outcome[n] is not None and outcome[n] < 0 for n in LATENCY_NAMES):
                    outcome["status"] = "measurement_error"   # values are kept as measured
                outcome["invariant_violations"] = _invariant_violations(r, t0)
                outcome["error_cause"] = _error_cause(outcome)
        outcomes.append(outcome)
        gaps += _pause_gaps(t, releases, effective_min_silence_ms)
    return outcomes, gaps, false_triggers


def _segments_hit(t, releases) -> int:
    """How many truth segments were reached by the speech of at least one ok release."""
    def reaches(r, start, end):
        return (r["status"] == "ok" and r["start_time"] < end and r["end_time"] > start
                and (r["speech_end_time"] or 0.0) > start)
    return sum(any(reaches(r, t["offset"] + s, t["offset"] + e) for r in releases) for s, e in t["segments"])


def _invariant_violations(r, t0) -> list:
    """Orderings of the recorded times that must hold for an ok release. Names of the broken ones.

    I1 vad_judged_negative: release_stream_time >= speech_end_time (both stream time), within
        FLOAT_EPSILON.
    I2 wall_before_stream: emitted_at - t0 >= release_stream_time, within
        WALL_BEFORE_STREAM_TOLERANCE. Premises: chunks are fed from t0 at real-time speed and never
        before their deadline (paced_chunks); emitted_at and t0 come from the same perf_counter.
        release_stream_time can be up to one frame ahead of the real audio (flush zero-padding).
    I3 result_before_release: ready_at >= emitted_at (same perf_counter), within FLOAT_EPSILON.
    """
    def below(a, b, tolerance):
        return a is not None and b is not None and a - b < -tolerance

    emitted = r["emitted_at"]
    violations = []
    if below(r["release_stream_time"], r["speech_end_time"], FLOAT_EPSILON):
        violations.append("vad_judged_negative")
    if below(None if emitted is None else emitted - t0, r["release_stream_time"], WALL_BEFORE_STREAM_TOLERANCE):
        violations.append("wall_before_stream")
    if below(r["ready_at"], emitted, FLOAT_EPSILON):
        violations.append("result_before_release")
    return violations


def _error_cause(outcome):
    violations = outcome["invariant_violations"]
    if "vad_judged_negative" in violations:
        return "code_bug"
    if violations:
        return "timing_mapping"
    if outcome["status"] != "measurement_error":
        return None
    stream_wait = outcome["vad_wait_stream"]
    # Released before the true end: an early VAD cut or a wrong truth label; we cannot tell which.
    if stream_wait is not None and stream_wait < 0:
        return "release_before_truth_unresolved"
    return "unresolved"


def _latencies(r, t0, truth_end) -> dict:
    """The four delays of a successful release, from the end of the true speech."""
    def diff(a, b):
        return None if a is None or b is None else a - b
    truth_wall = t0 + truth_end
    return {"vad_wait_stream": diff(r["release_stream_time"], truth_end),
            "vad_wait_wall": diff(r["emitted_at"], truth_wall),
            "vad_wait_vad_judged": diff(r["release_stream_time"], r["speech_end_time"]),
            "end_to_result": diff(r["ready_at"], truth_wall)}


def _pause_gaps(t, releases, effective_ms) -> list:
    """For each pause inside one item: did the VAD split there? (gap category i / guard / ii)"""
    ordered = sorted(releases, key=lambda r: r["start_time"])
    segs = [(t["offset"] + s, t["offset"] + e) for s, e in t["segments"]]
    gaps, eps = [], FLOAT_EPSILON
    for (prev_start, prev_end), (next_start, next_end) in zip(segs, segs[1:]):
        first, intra_split = None, False
        for i, r in enumerate(ordered):
            speech_end = r["speech_end_time"]
            if speech_end is None or not prev_start < speech_end <= next_start:
                continue
            if r["forced_split"]:
                # Length cut inside the previous or the next segment, not in the pause.
                if r["end_time"] < prev_end - FRAME_SECONDS or r["end_time"] > next_start + FRAME_SECONDS:
                    continue
            elif (speech_end + effective_ms / 1000 <= prev_end + eps
                  and i + 1 < len(ordered) and ordered[i + 1]["start_time"] < prev_end):
                # Released and restarted before the pause began: split inside the segment.
                # If the next release starts later, the boundary is in the pause (kept as `first`).
                intra_split = True
                continue
            first = i
            break
        split = (first is not None and first + 1 < len(ordered)
                 and ordered[first + 1]["start_time"] < next_end)
        gap_ms = (next_start - prev_end) * 1000
        category = ("i" if gap_ms <= effective_ms - 100 + eps
                    else "ii" if gap_ms >= effective_ms - eps else "guard")
        gaps.append({"item": t["id"], "repeat": t["repeat"], "gap_ms": gap_ms,
                     "category": category, "split": split, "intra_segment_split": intra_split})
    return gaps


def run_realtime(items, config, recognizer, translator, repeat, classifier_factory=None, snr_db=None,
                 noise_mode="legacy", measurement=None):
    """All audio files as one real-time stream. Returns (records, queue statistics).

    If `measurement` is a dict it is filled with the ground-truth comparison (see match_outcomes).
    """
    classifier_factory = classifier_factory or (lambda: SileroClassifier(config.vad_warmup_frames))
    audio_items = [item for item in items if "path" in item]
    if not audio_items:
        raise ValueError("--realtime needs at least one 'wav' item")
    cleans = [to_stt_format(*read_wav(item["path"])) for item in audio_items]   # truth comes from clean audio
    truths = [truth_segments(item, clean) for item, clean in zip(audio_items, cleans)]
    if noise_mode == "stream":
        audios = [_stream_noise_audio(item, clean, segs, snr_db)
                  for item, clean, (segs, _) in zip(audio_items, cleans, truths)]
    else:
        audios = [load_audio(item["path"], snr_db) for item in audio_items]
    offsets = np.concatenate([[0], np.cumsum([len(a) for a in audios])[:-1]]) / STT_SAMPLE_RATE
    effective_ms = math.ceil(config.vad_min_silence_ms / 32) * 32      # VAD frames are 32 ms
    meas = {"outcomes": [], "gaps": [], "false_triggers": [], "non_speech_seconds": 0.0,
            "no_truth_units": 0,
            "truth_sources": {}, "noise_mode": noise_mode, "effective_min_silence_ms": effective_ms,
            "neg_threshold": max(config.vad_threshold - 0.15, 0.01), "block_frames": config.vad_block_frames,
            "vad": {"frames": 0, "utterances": 0, "forced_splits": 0, "discarded_short": 0,
                    "queue_dropped": 0, "vad_seconds": 0.0},
            "gate": {"skipped_blocks": 0, "classified_blocks": 0}}
    for _, source in truths:
        meas["truth_sources"][source] = meas["truth_sources"].get(source, 0) + 1
    records, queues = [], {"speech_dropped": 0, "text_dropped": 0, "unfinished": 0,
                           "speech_peak": 0, "text_peak": 0}
    chunk_samples = max(1, int(STT_SAMPLE_RATE * config.chunk_ms / 1000))
    for run in range(repeat):
        stream = np.concatenate(audios)
        ends = np.cumsum([len(a) for a in audios]) / STT_SAMPLE_RATE
        arrivals = ArrivalClock(keep_seconds=len(stream) / STT_SAMPLE_RATE + 30)
        recognizer.diagnostics.clear()
        t0 = []
        gate = SilenceGate(classifier_factory())
        result = translate_stream(
            paced_chunks(stream, chunk_samples, arrivals, on_start=t0.append), config, recognizer,
            translator, classifier=gate, speech_end_clock=arrivals.time_of, keep_release_log=True)
        truth_items = [{"id": item["id"], "group": item.get("group") or item["id"], "offset": float(off),
                        "segments": segs, "source": source, "repeat": run}
                       for item, off, (segs, source) in zip(audio_items, offsets, truths) if segs]
        meas["no_truth_units"] += sum(1 for segs, _ in truths if not segs)
        by_start = {s.start_time: s for s in result.segments}
        releases = [dict(r, status=by_start[r["start_time"]].status if r["start_time"] in by_start else "lost",
                         ready_at=by_start[r["start_time"]].ready_at if r["start_time"] in by_start else None)
                    for r in result.releases]
        outcomes, gaps, triggers = match_outcomes(truth_items, releases, t0[0] if t0 else 0.0, effective_ms)
        meas["outcomes"] += outcomes
        meas["gaps"] += gaps
        meas["false_triggers"] += triggers
        meas["non_speech_seconds"] += len(stream) / STT_SAMPLE_RATE - sum(
            e - s for t in truth_items for s, e in t["segments"])
        for name in meas["vad"]:
            meas["vad"][name] += getattr(result.stats, name)
        meas["gate"]["skipped_blocks"] += gate.skipped_blocks
        meas["gate"]["classified_blocks"] += gate.classified_blocks
        for s in result.segments:
            # An item is chosen by the largest overlap with its speech; no overlap -> by position.
            fits = [(_overlap({"start_time": s.start_time, "end_time": s.end_time}, t), t["id"]) for t in truth_items]
            best = max(fits, default=(0.0, None), key=lambda f: f[0])
            if best[0] > 0:
                item_id = best[1]
            else:
                index = min(int(np.searchsorted(ends, (s.start_time + s.end_time) / 2)), len(ends) - 1)
                item_id = audio_items[index]["id"]
            record = {"item": item_id, "repeat": run, "start": s.start_time,
                      "end": s.end_time, "status": s.status, "en": s.source_text,
                      "vad_wait": s.vad_wait_seconds, "speech_wait": s.speech_wait_seconds,
                      "stt": s.stt_seconds,
                      "diagnostics": recognizer.diagnostics.get(f"utt@{s.start_time:.1f}s")}
            if s.status == "ok":
                record.update(ko=s.translated_text, text_wait=s.text_wait_seconds,
                              translation=s.translation_seconds, latency=s.latency_seconds)
            records.append(record)
        queues["speech_dropped"] += result.speech_dropped
        queues["text_dropped"] += result.text_dropped
        queues["unfinished"] += result.unfinished
        queues["speech_peak"] = max(queues["speech_peak"], result.speech_peak)
        queues["text_peak"] = max(queues["text_peak"], result.text_peak)
    if measurement is not None:
        measurement.update(meas)
    return records, queues


def describe(values) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return None
    return {"count": len(values), "avg": float(np.mean(values)), "p50": float(np.percentile(values, 50)),
            "p95": float(np.percentile(values, 95)), "max": float(max(values))}


def _bootstrap_ci(medians_by_group, resamples=1000):
    """95% CI of the median of item medians, resampling whole groups (seed 0 -> repeatable)."""
    groups = [medians_by_group[g] for g in sorted(medians_by_group)]
    rng = np.random.default_rng(0)
    stats = [float(np.median([v for i in rng.integers(0, len(groups), len(groups)) for v in groups[i]]))
             for _ in range(resamples)]
    return [float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5))]


def _item_medians(outcomes, name, forced):
    """{item: (group, median over repeats)} of successful outcomes (ok, forced as asked, not merged)."""
    values = {}
    for o in outcomes:
        if o["status"] == "ok" and o["forced"] == forced and not o["merged"] and o[name] is not None:
            values.setdefault((o["item"], o["group"]), []).append(o[name])
    return {item: (group, float(np.median(v))) for (item, group), v in values.items()}


def _integrity_summary(outcomes) -> dict:
    """Diagnostics next to the status counts: an ok status does not mean the speech was kept whole."""
    def intact(o):
        return (o["status"] == "ok" and not o["vad_end_early"] and not o["stt_input_truncated"]
                and not o["fragment_failures"] and o["segments_hit"] == o["segments_total"]
                and not o["invariant_violations"])

    def per_unit(count):
        return count / len(outcomes) if outcomes else None

    causes, violations = {}, {}
    for o in outcomes:
        if o["error_cause"]:
            causes[o["error_cause"]] = causes.get(o["error_cause"], 0) + 1
        for name in o["invariant_violations"]:
            violations[name] = violations.get(name, 0) + 1
    kept = [o for o in outcomes if intact(o)]
    fast = [o for o in kept if o["end_to_result"] is not None and o["end_to_result"] < 1.0]
    return {"units": len(outcomes),
            "ok": sum(o["status"] == "ok" for o in outcomes),
            "ok_intact": len(kept),
            "ok_intact_rate": per_unit(len(kept)),
            "under_1s_intact_rate": per_unit(len(fast)),
            "vad_end_early": sum(o["vad_end_early"] is True for o in outcomes),
            "stt_input_truncated": sum(o["stt_input_truncated"] is True for o in outcomes),
            "with_fragment_failures": sum(bool(o["fragment_failures"]) for o in outcomes),
            "with_missing_segments": sum(o["segments_hit"] < o["segments_total"] for o in outcomes),
            "ok_with_invariant_violations": sum(o["status"] == "ok" and bool(o["invariant_violations"])
                                                for o in outcomes),
            "error_causes": causes, "invariant_violations": violations}


def summarize_outcomes(outcomes, gaps, false_triggers, non_speech_seconds) -> dict:
    """Aggregate match_outcomes results. Repeats of one item count as one sample (median first)."""
    counts = {s: 0 for s in STATUSES}
    for o in outcomes:
        counts[o["status"]] = counts.get(o["status"], 0) + 1
    latency = {}
    for name in LATENCY_NAMES:
        medians = _item_medians(outcomes, name, forced=False)
        stats = describe(m for _, m in medians.values())
        if stats:
            by_group = {}
            for group, m in medians.values():
                by_group.setdefault(group, []).append(m)
            stats["ci95"] = _bootstrap_ci(by_group)
            stats["ci_groups"] = len(by_group)
        latency[name] = stats
    forced_medians = _item_medians(outcomes, "end_to_result", forced=True)

    def achieved(o):   # ok and under one second
        return o["status"] == "ok" and o["end_to_result"] is not None and o["end_to_result"] < 1.0

    def rate(units):
        return sum(achieved(o) for o in units) / len(units) if units else None

    merged_units = [o for o in outcomes if o["merged"]]
    success = [o for o in outcomes if o["status"] == "ok" and not o["forced"] and not o["merged"]
               and o["end_to_result"] is not None]
    # A unit that is both forced and merged is counted in both kinds.
    by_kind = {"normal": rate([o for o in outcomes if not o["forced"] and not o["merged"]]),
               "forced": rate([o for o in outcomes if o["forced"]]),
               "merged": rate(merged_units)}
    merged_medians = {}
    for o in merged_units:
        if o["status"] == "ok" and o["end_to_result"] is not None:
            merged_medians.setdefault(o["item"], []).append(o["end_to_result"])
    split = {}
    for category in ("i", "guard", "ii"):
        chosen = [g for g in gaps if g["category"] == category]
        n_split = sum(g["split"] for g in chosen)
        split[category] = {"gaps": len(chosen), "splits": n_split, "rate": n_split / len(chosen) if chosen else None,
                           "intra_segment_splits": sum(bool(g.get("intra_segment_split")) for g in chosen)}
    by_gap = {}
    for g in gaps:
        if g["category"] == "ii":
            by_gap.setdefault(str(int(round(g["gap_ms"]))), []).append(g["split"])
    split["ii"]["by_gap_ms"] = {k: sum(v) / len(v) for k, v in by_gap.items()}
    return {
        "units": len(outcomes),
        "repeats": len({o["repeat"] for o in outcomes}),
        "independent_samples": len({o["group"] for o in outcomes}),
        "status_counts": counts,
        "outcome_latency": latency,
        "forced": {"units": sum(o["forced"] for o in outcomes),
                   "end_to_result": describe(m for _, m in forced_medians.values())},
        "merged_units": len(merged_units),
        "merged_end_to_result": describe(float(np.median(v)) for v in merged_medians.values()),
        "under_1s_rate": rate(outcomes),
        "under_1s_by_kind": by_kind,
        "under_1s_success_rate": rate(success),
        "split": split,
        "integrity": _integrity_summary(outcomes),
        "merges": len({tuple(k) for o in outcomes for k in o["merge_keys"]}),
        "missed": counts["missed"],
        "false_triggers": len(false_triggers),
        "false_triggers_per_minute": len(false_triggers) / (non_speech_seconds / 60) if non_speech_seconds > 0 else None,
    }


def summarize(items, records, measurement=None, repeat=None) -> dict:
    summary = {name: describe(r.get(name) for r in records) for name in METRICS}
    diagnosed = [r for r in records if r.get("diagnostics")]
    retried = [r for r in diagnosed if r["diagnostics"]["fallback_attempts"]]
    summary["decoding"] = {
        "utterances": len(diagnosed),
        "with_fallback": len(retried),
        "multiple_windows": sum(1 for r in diagnosed if r["diagnostics"]["encoder_calls"] > 1),
        "stt_with_fallback": describe(r["stt"] for r in retried),
        "stt_without_fallback": describe(r["stt"] for r in diagnosed if r not in retried),
        "encoder_seconds": describe(r["diagnostics"]["encoder_seconds"] for r in diagnosed),
        "decode_seconds": describe(r["diagnostics"]["decode_seconds"] for r in diagnosed),
        "cpu_cores": describe(r["diagnostics"]["cpu_cores"] for r in diagnosed),
    }
    errors = words = first_lost = last_lost = 0
    per_item = {}
    for item in items:
        if not item.get("reference"):
            continue
        # With `repeat`, a run that produced no record at all still counts (as deletions).
        runs = range(repeat) if repeat is not None else sorted({r["repeat"] for r in records})
        for run in runs:
            heard = " ".join(r["en"] for r in records if r["item"] == item["id"] and r["repeat"] == run)
            e, n = word_errors(item["reference"], heard)
            errors, words = errors + e, words + n
            per_item.setdefault(item["id"], []).append(e / n if n else None)
            edges = edge_errors(item["reference"], heard)
            first_lost += edges["first"] in ("del", "sub")
            last_lost += edges["last"] in ("del", "sub")
    summary["wer"] = {"value": errors / words, "errors": errors, "reference_words": words,
                      "per_item": per_item, "first_word_losses": first_lost,
                      "last_word_losses": last_lost} if words else None
    if measurement:
        summary.update(measurement_version=2, latency_definition=LATENCY_DEFINITION,
                       **summarize_outcomes(measurement["outcomes"], measurement["gaps"],
                                            measurement["false_triggers"], measurement["non_speech_seconds"]))
        for key in ("noise_mode", "truth_sources", "no_truth_units", "vad", "gate", "effective_min_silence_ms",
                    "neg_threshold", "block_frames"):
            summary[key] = measurement[key]
    return summary


def format_report(report) -> str:
    lines = ["item                 rep  audio   STT  dec  temps          MT     latency  text"]
    for r in report["records"]:
        d = r.get("diagnostics") or {}
        temps = ",".join(f"{a['temperature']:.1f}" for a in d.get("attempts", []))
        number = lambda v: "    -" if v is None else f"{v:5.2f}"
        lines.append(f"{r['item'][:20]:20} {r['repeat']:3} {number(d.get('audio_seconds'))} "
                     f"{number(r.get('stt'))} {d.get('decode_calls', 0):4}  {temps[:14]:14}"
                     f"{number(r.get('translation'))} {number(r.get('latency'))}   "
                     f"{r.get('en', '')} -> {r.get('ko', '(' + r['status'] + ')')}")
    summary = report["summary"]
    lines.append("\nseconds              avg    p50    p95    max   count")
    rows = [(name, summary[name]) for name in METRICS]
    rows += [(name, summary["decoding"][name]) for name in
             ("stt_with_fallback", "stt_without_fallback", "encoder_seconds", "decode_seconds")]
    for name, s in rows:
        if s:
            lines.append(f"{name:20} {s['avg']:5.2f}  {s['p50']:5.2f}  {s['p95']:5.2f}  "
                         f"{s['max']:5.2f}  {s['count']:5}")
    decoding = summary["decoding"]
    lines.append(f"decoding: {decoding['with_fallback']} of {decoding['utterances']} utterances retried "
                 f"(temperature fallback), {decoding['multiple_windows']} needed more than one window")
    wer = summary["wer"]
    lines.append("WER: n/a (no reference)" if wer is None else
                 f"WER: {100 * wer['value']:.1f}% ({wer['errors']} errors / {wer['reference_words']} words)")
    if (summary.get("measurement_version") or 0) >= 2:
        e2r = (summary["outcome_latency"] or {}).get("end_to_result")
        lines.append("end_to_result (overlay not included): " + (
            "n/a" if not e2r else f"p50 {e2r['p50']:.2f}s, 95% CI {e2r['ci95'][0]:.2f}-{e2r['ci95'][1]:.2f}s "
                                 f"({e2r['ci_groups']} groups), {e2r['count']} items"))
        pct = lambda v: "n/a" if v is None else f"{100 * v:.0f}%"
        lines.append(f"under 1s: all units {pct(summary['under_1s_rate'])}, "
                     f"successful normal units {pct(summary['under_1s_success_rate'])}")
        lines.append(f"outcomes: {summary['status_counts']}, independent samples "
                     f"{summary['independent_samples']}, forced {summary['forced']['units']}, "
                     f"merged {summary['merged_units']}, no truth {summary['no_truth_units']}")
        lines.append(f"split: {summary['split']}, merges {summary['merges']}, "
                     f"false triggers {summary['false_triggers']}")
        if summary.get("integrity"):    # reports written before this key existed do not have it
            lines.append(f"integrity: {summary['integrity']}")
    if wer and "first_word_losses" in wer:
        lines.append(f"first/last word losses: {wer['first_word_losses']} / {wer['last_word_losses']}")
    if report["queues"]:
        lines.append(f"queues: {report['queues']}")
    resources = report["resources"]
    lines.append(f"resources: cpu {resources['cpu_cores']:.2f} cores avg over {resources['seconds']:.1f}s, "
                 f"memory after loading / peak: {resources['memory_loaded_mb']} / "
                 f"{resources['memory_peak_mb']} MB")
    return "\n".join(lines)


def build_recognizer(config, stt_threads, overrides):
    """A normal Recognizer; thread count and extra transcribe() options are injected for tests."""
    factory = None
    if stt_threads is not None:
        def factory(c):
            from faster_whisper import WhisperModel
            return WhisperModel(c.stt_model, device=c.stt_device, compute_type=c.stt_compute_type,
                                download_root=c.stt_model_dir, cpu_threads=stt_threads)
    recognizer = Recognizer(config, model_factory=factory)
    model = recognizer.load_model()
    probe = WhisperProbe()
    probe.attach(model)
    original = model.transcribe
    # Effective options = library defaults, then what Recognizer passes, then the overrides.
    effective = {k: p.default for k, p in inspect.signature(original).parameters.items()
                 if p.default is not inspect.Parameter.empty}
    effective.update(transcribe_options(config))
    effective.update(overrides)
    if overrides:
        model.transcribe = lambda audio, **kw: original(audio, **{**kw, **overrides})
    return ProbedRecognizer(recognizer, probe), effective


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Benchmark VAD -> STT -> translation")
    parser.add_argument("manifest")
    parser.add_argument("--config", help="path to a JSON config file")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--realtime", action="store_true", help="real-time stream through the queues")
    parser.add_argument("--whole-file", action="store_true", help="skip VAD splitting (not with --realtime)")
    parser.add_argument("--label", default="", help="added to the report file name")
    parser.add_argument("--output", default="benchmarks/results", help="report folder")
    parser.add_argument("--snr", type=float, help="add white noise at this signal-to-noise ratio (dB)")
    parser.add_argument("--noise-mode", choices=("legacy", "stream"), default="legacy",
                        help="stream: noise over the whole stream incl. tail, scaled to the speech "
                             "RMS (--realtime only); legacy: as before")
    parser.add_argument("--reverse", action="store_true",
                        help="play each file backwards to provoke retries (not with --realtime)")
    parser.add_argument("--stt-threads", type=int, help="CPU threads for Whisper")
    parser.add_argument("--temperature", help="e.g. 0 (no fallback) or 0,0.2,0.4")
    parser.add_argument("--initial-prompt")
    parser.add_argument("--hotwords")
    parser.add_argument("--no-speech-threshold", type=float)
    parser.add_argument("--condition-on-previous-text", choices=("on", "off"))
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be >= 1")
    if args.realtime and args.whole_file:
        parser.error("--whole-file cannot be used with --realtime")
    if args.realtime and args.reverse:
        parser.error("--reverse cannot be used with --realtime")
    return args


def stt_overrides(args) -> dict:
    overrides = {}
    if args.temperature is not None:
        overrides["temperature"] = [float(t) for t in args.temperature.split(",")]
    for name in ("initial_prompt", "hotwords", "no_speech_threshold"):
        if getattr(args, name) is not None:
            overrides[name] = getattr(args, name)
    if args.condition_on_previous_text:
        overrides["condition_on_previous_text"] = args.condition_on_previous_text == "on"
    return overrides


def main(argv=None) -> int:
    args = parse_args(argv)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")        # never download during a benchmark
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    logging.basicConfig(level=logging.WARNING)
    try:
        items = load_manifest(args.manifest)
        config = load_config(args.config)
        overrides = stt_overrides(args)
        recognizer, effective = build_recognizer(config, args.stt_threads, overrides)
        translator = Translator(config)
        translator.load_model()
        loaded = memory_mb()
        # The first inference is slower (memory allocation): run each model once, unmeasured.
        recognizer.transcribe_audio(np.zeros(STT_SAMPLE_RATE, np.float32), label="warmup")
        translator.translate("Hello.")
        recognizer.diagnostics.clear()
        wall, cpu = time.perf_counter(), time.process_time()
        measurement = {}
        if args.realtime:
            records, queues = run_realtime(items, config, recognizer, translator, args.repeat, snr_db=args.snr,
                                           noise_mode=args.noise_mode, measurement=measurement)
        else:
            records, queues = run_isolated(items, config, recognizer, translator, args.repeat,
                                           args.whole_file, snr_db=args.snr,
                                           reverse=args.reverse), None
        wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
    except (OSError, ValueError, AudioError, SttError, TranslationError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    peak = memory_mb()
    report = {
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "realtime" if args.realtime else "whole-file" if args.whole_file else "isolated",
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "processor": platform.processor(), "logical_cpus": os.cpu_count(),
                        "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS")},
        "config": asdict(config),
        "stt_threads": args.stt_threads or "library default",
        "stt_options": effective,
        "snr_db": args.snr,
        "reverse": args.reverse,
        "noise_mode": args.noise_mode if args.realtime else "legacy",   # stream applies to --realtime only
        "records": records,
        "queues": queues,
        "summary": summarize(items, records, measurement=measurement, repeat=args.repeat),
        "measurement": measurement or None,   # per item outcomes, pause gaps, false triggers (no text)
        "resources": {"seconds": wall, "cpu_cores": cpu / wall if wall else 0.0,
                      "memory_loaded_mb": round(loaded[0]) if loaded else None,
                      "memory_peak_mb": round(peak[1]) if peak else None},
    }
    folder = Path(args.output)
    folder.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y%m%d-%H%M%S") + (f"-{args.label}" if args.label else "") + ".json"
    (folder / name).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), "utf-8")
    print(format_report(report))
    print(f"report: {folder / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
