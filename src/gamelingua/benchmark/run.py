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
import os
import platform
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from gamelingua.audio.capture_cli import memory_mb
from gamelingua.audio.preprocess import STT_SAMPLE_RATE, AudioError, read_wav, to_stt_format
from gamelingua.audio.vad import SileroClassifier, StreamingSegmenter, Utterance
from gamelingua.benchmark.probe import WhisperProbe
from gamelingua.benchmark.wer import word_errors
from gamelingua.config import load_config
from gamelingua.integration.live import ArrivalClock, SilenceGate
from gamelingua.integration.stream import translate_stream
from gamelingua.stt.recognizer import Recognizer, SttError, transcribe_options
from gamelingua.translation.errors import TranslationError
from gamelingua.translation.translator import Translator

TAIL_SECONDS = 1.0     # silence after each file, so the VAD ends the utterance as in live use
METRICS = ("vad_wait", "speech_wait", "stt", "text_wait", "translation", "latency")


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
    return items


def add_noise(audio, snr_db, seed=0) -> np.ndarray:
    """White noise at the given signal-to-noise ratio. Same seed -> same noise every run."""
    rms = float(np.sqrt(np.mean(np.square(audio)))) if len(audio) else 0.0
    noise = np.random.default_rng(seed).standard_normal(len(audio)) * rms / 10 ** (snr_db / 20)
    return np.clip(audio + noise, -1.0, 1.0).astype(np.float32)


def load_audio(path, snr_db=None, reverse=False) -> np.ndarray:
    audio = to_stt_format(*read_wav(path))
    if reverse:        # unintelligible speech: a repeatable way to trigger decoding retries
        audio = audio[::-1].copy()
    if snr_db is not None:
        audio = add_noise(audio, snr_db)
    return np.concatenate([audio, np.zeros(int(TAIL_SECONDS * STT_SAMPLE_RATE), np.float32)])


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


def paced_chunks(audio, chunk_samples, arrivals, clock=time.perf_counter, sleep=time.sleep):
    """Yield chunks at the speed of real audio (deadline based, so delays do not add up)."""
    started = clock()
    for begin in range(0, len(audio), chunk_samples):
        chunk = audio[begin:begin + chunk_samples]
        delay = started + (begin + len(chunk)) / STT_SAMPLE_RATE - clock()
        if delay > 0:
            sleep(delay)
        arrivals.add(len(chunk))
        yield chunk


def run_realtime(items, config, recognizer, translator, repeat, classifier_factory=None, snr_db=None):
    """All audio files as one real-time stream. Returns (records, queue statistics)."""
    classifier_factory = classifier_factory or (lambda: SileroClassifier(config.vad_warmup_frames))
    audio_items = [item for item in items if "path" in item]
    if not audio_items:
        raise ValueError("--realtime needs at least one 'wav' item")
    audios = [load_audio(item["path"], snr_db) for item in audio_items]
    records, queues = [], {"speech_dropped": 0, "text_dropped": 0, "unfinished": 0,
                           "speech_peak": 0, "text_peak": 0}
    chunk_samples = max(1, int(STT_SAMPLE_RATE * config.chunk_ms / 1000))
    for run in range(repeat):
        stream = np.concatenate(audios)
        ends = np.cumsum([len(a) for a in audios]) / STT_SAMPLE_RATE
        arrivals = ArrivalClock(keep_seconds=len(stream) / STT_SAMPLE_RATE + 30)
        recognizer.diagnostics.clear()
        result = translate_stream(
            paced_chunks(stream, chunk_samples, arrivals), config, recognizer, translator,
            classifier=SilenceGate(classifier_factory()), speech_end_clock=arrivals.time_of)
        for s in result.segments:
            index = min(int(np.searchsorted(ends, (s.start_time + s.end_time) / 2)), len(ends) - 1)
            record = {"item": audio_items[index]["id"], "repeat": run, "start": s.start_time,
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
    return records, queues


def describe(values) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return None
    return {"count": len(values), "avg": float(np.mean(values)), "p50": float(np.percentile(values, 50)),
            "p95": float(np.percentile(values, 95)), "max": float(max(values))}


def summarize(items, records) -> dict:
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
    errors = words = 0
    per_item = {}
    for item in items:
        if not item.get("reference"):
            continue
        for run in sorted({r["repeat"] for r in records}):
            heard = " ".join(r["en"] for r in records if r["item"] == item["id"] and r["repeat"] == run)
            e, n = word_errors(item["reference"], heard)
            errors, words = errors + e, words + n
            per_item.setdefault(item["id"], []).append(e / n if n else None)
    summary["wer"] = {"value": errors / words, "errors": errors, "reference_words": words,
                      "per_item": per_item} if words else None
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
        if args.realtime:
            records, queues = run_realtime(items, config, recognizer, translator, args.repeat, snr_db=args.snr)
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
        "records": records,
        "queues": queues,
        "summary": summarize(items, records),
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
