"""STT setting experiments on top of the benchmark module (accuracy, latency, hallucinations).

Usage (PYTHONPATH=src; models and TTS audio must already be on disk, nothing is downloaded):
    python benchmarks/stt_experiment.py compare   # fallback vs temperature 0 vs temp 0 + prompt
    python benchmarks/stt_experiment.py hallucination   # VAD blocking and segment filter metrics
    python benchmarks/stt_experiment.py sweep     # one variable at a time, one process per setting
    python benchmarks/stt_experiment.py paired    # latency of beam / prompt settings, interleaved
    python benchmarks/stt_experiment.py report benchmarks/results/stt-opt/<sweep folder>

Audio (see make_tts_samples.ps1):
    make_tts_samples.ps1
    make_tts_samples.ps1 -SentencesFile negative_sentences.json -OutDir data/negative
                                            # needed by compare and hallucination

Results contain recognized text and go to benchmarks/results/ (ignored by git).
Latency depends heavily on the machine state: compare settings within one run only.
"""
import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from gamelingua.audio.capture_cli import memory_mb
from gamelingua.audio.preprocess import STT_SAMPLE_RATE
from gamelingua.audio.vad import SileroClassifier
from gamelingua.benchmark.probe import WhisperProbe
from gamelingua.benchmark.run import (build_recognizer, load_audio, load_manifest, run_isolated,
                                      segment_audio)
from gamelingua.benchmark.wer import normalize_words, word_errors
from gamelingua.config import FALLBACK_TEMPERATURES, VALORANT_PROMPT, load_config
from gamelingua.integration.live import SilenceGate
from gamelingua.integration.stream import translate_stream
from gamelingua.stt.recognizer import Recognizer, transcribe_options

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path("benchmarks/data/manifest.json")
NEGATIVE_MANIFEST = Path("benchmarks/data/negative/manifest.json")
RESULTS = Path("benchmarks/results/stt-opt")
SNRS = (None, 20, 10, 5, 0)
NEGATIVE_SNRS = (None, 10, 0)
SEED = 0
# Terms spoken in sentences.json (recognition rate).
TERMS = ("enemies", "a main", "rotate", "b site", "spike", "rifle", "round", "flank", "plant")
# Words of the prompt: any occurrence beyond the reference counts as a wrong insertion.
PROMPT_WORDS = ("valorant", "callouts", "spike", "plant", "defuse", "rotate", "flank", "rush", "peek",
                "site", "main", "mid", "heaven", "rifle", "vandal", "phantom", "operator", "eco",
                "round", "enemies")
HOTWORDS = VALORANT_PROMPT.split(": ", 1)[1].rstrip(".")

SWEEP = {  # name: exactly one change against the baseline
    "baseline": {},
    "temp-limited": {"overrides": {"temperature": [0.0, 0.2, 0.4]}},
    "temp-zero": {"overrides": {"temperature": [0.0]}},
    "threads-1": {"threads": 1},
    "threads-2": {"threads": 2},
    "threads-4": {"threads": 4},
    "beam-3": {"beam": 3},
    "beam-5": {"beam": 5},
    "hotwords": {"overrides": {"hotwords": HOTWORDS}},
    "initial-prompt": {"overrides": {"initial_prompt": VALORANT_PROMPT}},
}
REVERSE_CONFIGS = ("baseline", "temp-limited", "temp-zero")   # retry diagnosis only
PAIRED = ("baseline", "beam-3", "beam-5", "hotwords", "initial-prompt")
COMPARE = ("baseline", "temp-zero", "temp-zero+prompt")
FILTERS = {  # candidate rules, evaluated offline: True = the segment would be dropped
    "compression_ratio > 2.4": lambda s: s["compression_ratio"] > 2.4,
    "no_speech_prob > 0.6": lambda s: s["no_speech_prob"] > 0.6,
    "avg_logprob < -1.0": lambda s: s["avg_logprob"] < -1.0,
}
CALLOUTS = ("Go, go, go!", "Go, go, go, go, go, go, go, go!", "No, no, no, no, no, no, no, no!",
            "B, B, B, B, B, B, B, B, B, B!", "Push push push push push push push push!")


def baseline_config(beam=1):
    """faster-whisper's fallback without a prompt, independent of the current product defaults."""
    return replace(load_config(None), stt_temperature=FALLBACK_TEMPERATURES,
                   stt_use_initial_prompt=False, stt_beam_size=beam)


def variant_options(name) -> dict:
    if name == "temp-zero+prompt":
        return transcribe_options(replace(baseline_config(), stt_temperature=(0.0,),
                                          stt_use_initial_prompt=True,
                                          stt_initial_prompt=VALORANT_PROMPT))
    spec = SWEEP[name]
    return {**transcribe_options(baseline_config(spec.get("beam", 1))), **spec.get("overrides", {})}


def count(phrase, text) -> int:
    return f" {' '.join(normalize_words(text))} ".count(f" {phrase} ")


def score(pairs) -> dict:
    """`pairs` is a list of (reference, recognized text)."""
    errors = words = hit = total = inserted = 0
    for reference, heard in pairs:
        e, n = word_errors(reference, heard)
        errors, words = errors + e, words + n
        for term in TERMS:
            wanted = count(term, reference)
            total, hit = total + wanted, hit + min(wanted, count(term, heard))
        inserted += sum(max(0, count(w, heard) - count(w, reference)) for w in PROMPT_WORDS)
    return {"wer": errors / words if words else None, "errors": errors, "words": words,
            "term_hits": hit, "terms": total, "inserted_prompt_words": inserted}


def timing(values) -> str:
    return (f"avg {np.mean(values):.2f} p95 {np.percentile(values, 95):.2f} "
            f"max {max(values):.2f} (n={len(values)})")


def on_ac_power():
    """True / False on Windows, None if unknown. Battery operation changes the timings."""
    if sys.platform != "win32":
        return None
    status = (ctypes.c_ubyte * 12)()          # SYSTEM_POWER_STATUS, first byte = AC line status
    if not ctypes.windll.kernel32.GetSystemPowerStatus(status):
        return None
    return {0: False, 1: True}.get(status[0])


def speech_items(manifest) -> list:
    return [item for item in load_manifest(manifest) if "path" in item]


def utterances_of(items, snr) -> list:
    """(item, audio) for every utterance the product VAD finds. The noise seed is fixed."""
    config = baseline_config()
    found = []
    for item in items:
        for utt in segment_audio(load_audio(item["path"], snr), config, False,
                                 lambda: SileroClassifier(config.vad_warmup_frames)):
            found.append((item, utt.audio))
    return found


def load_probed_model():
    model = Recognizer(baseline_config()).load_model()
    probe = WhisperProbe()
    probe.attach(model)
    list(model.transcribe(np.zeros(STT_SAMPLE_RATE, np.float32), **variant_options("baseline"))[0])
    return model, probe


def run_variants(model, probe, audio, names, shift) -> dict:
    """Every variant on the same audio; who goes first rotates, so speed drift hits all equally."""
    import ctranslate2

    shift %= len(names)
    results = {}
    for name in names[shift:] + names[:shift]:
        ctranslate2.set_random_seed(SEED)      # only matters for sampled retries
        probe.reset()
        start = time.perf_counter()
        text = " ".join(s.text.strip() for s in model.transcribe(audio, **variant_options(name))[0])
        results[name] = {"text": text.strip(), "seconds": time.perf_counter() - start,
                         "retries": probe.summary()["fallback_attempts"]}
    return results


# --- compare: old fallback vs temperature 0 vs temperature 0 + prompt --------------------------

def non_speech_inputs() -> list:
    """(name, audio) without any speech. Fixed seed -> identical every run."""
    rng = np.random.default_rng(SEED)
    rate = STT_SAMPLE_RATE

    def noise(rms, seconds=3):
        return (rng.standard_normal(rate * seconds) * rms).astype(np.float32)

    brown = np.cumsum(rng.standard_normal(rate * 3))
    brown = (brown - brown.mean()) / brown.std() * 0.05
    tone = 0.1 * np.sin(2 * np.pi * 440 * np.arange(rate * 3) / rate)
    bursts = np.zeros(rate * 3)
    for begin in range(rate // 4, rate * 3 - rate // 4, rate // 2):     # shot-like bursts
        length = rate // 10
        bursts[begin:begin + length] = rng.standard_normal(length) * np.exp(-np.arange(length) / 300) * 0.5
    return [("silence-1s", np.zeros(rate, np.float32)), ("silence-5s", np.zeros(rate * 5, np.float32)),
            ("white-0.001", noise(0.001)), ("white-0.01", noise(0.01)), ("white-0.1", noise(0.1)),
            ("brown", np.clip(brown, -1, 1).astype(np.float32)), ("tone-440", tone.astype(np.float32)),
            ("bursts", np.clip(bursts, -1, 1).astype(np.float32))]


def compare(args) -> None:
    deadline = time.time() + args.timeout
    groups = {"game": (speech_items(MANIFEST), SNRS),
              "non-game": (speech_items(NEGATIVE_MANIFEST), NEGATIVE_SNRS)}
    model, probe = load_probed_model()
    records, vad_passed, complete = [], {}, True
    inputs = []                                    # (group, condition, name, reference, audio)
    for group, (items, snrs) in groups.items():
        for snr in snrs:
            for item, audio in utterances_of(items, snr):
                inputs.append((group, "clean" if snr is None else f"snr{snr}", item["id"],
                               item["reference"], audio))
    config = baseline_config()
    for name, audio in non_speech_inputs():
        vad_passed[name] = len(segment_audio(audio, config, False,
                                             lambda: SileroClassifier(config.vad_warmup_frames)))
        inputs.append(("non-speech", "direct", name, "", audio))   # as if the VAD let it through
    for index, (group, condition, name, reference, audio) in enumerate(inputs):
        if time.time() > deadline:
            complete = False
            break
        for variant, result in run_variants(model, probe, audio, COMPARE, index).items():
            records.append(dict(result, group=group, condition=condition, item=name,
                                reference=reference, variant=variant))
    peak = memory_mb()
    output = RESULTS / f"compare-{time.strftime('%Y%m%d-%H%M%S')}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"complete": complete, "ac_power": on_ac_power(), "seed": SEED,
                                  "vad_utterances_on_non_speech": vad_passed,
                                  "memory_peak_mb": round(peak[1]) if peak else None,
                                  "records": records}, ensure_ascii=False, indent=1), "utf-8")
    print(f"complete: {complete}, AC power: {on_ac_power()}, VAD on non-speech: {vad_passed}")
    for group in ("game", "non-game", "non-speech"):
        print(f"\n== {group}")
        base = [r for r in records if r["group"] == group and r["variant"] == "baseline"]
        for variant in COMPARE:
            rows = [r for r in records if r["group"] == group and r["variant"] == variant]
            if not rows:
                continue
            seconds = [r["seconds"] for r in rows]
            ratio = np.median([r["seconds"] / b["seconds"] for r, b in zip(rows, base)])
            line = f"{variant:17} {timing(seconds)} ratio {ratio:.2f} retries {sum(r['retries'] for r in rows)}"
            if group == "non-speech":
                line += f" | non-empty {sum(bool(r['text']) for r in rows)}/{len(rows)}"
                line += f" | inserted prompt words {score([('', r['text']) for r in rows])['inserted_prompt_words']}"
            else:
                s = score([(r["reference"], r["text"]) for r in rows])
                line += f" | WER {100 * s['wer']:.1f}% ({s['errors']}/{s['words']})"
                line += f" | terms {s['term_hits']}/{s['terms']} | inserted prompt words {s['inserted_prompt_words']}"
                for condition in dict.fromkeys(r["condition"] for r in rows):
                    c = score([(r["reference"], r["text"]) for r in rows if r["condition"] == condition])
                    line += f" | {condition} {100 * c['wer']:.1f}"
            print(line)
            for r, b in zip(rows, base):
                if group == "non-speech" and r["text"]:
                    print(f"     {r['item']}: {r['text'][:120]!r}")
                elif group != "non-speech" and normalize_words(r["text"]) != normalize_words(b["text"]):
                    print(f"     {r['condition']} {r['item']}: {b['text']!r} -> {r['text']!r}")
    print(f"\nreport: {output}")


# --- hallucination: does the VAD block it, and could segment metrics filter it? -----------------

def live_utterances(audio) -> list:
    """(start, end) of the utterances the live path (SilenceGate + queues) would send to STT."""
    config = baseline_config()
    heard = SimpleNamespace(load_model=lambda: None,
                            transcribe_audio=lambda a, label="": SimpleNamespace(text="", elapsed_seconds=0.0))
    chunk = int(STT_SAMPLE_RATE * config.chunk_ms / 1000)
    result = translate_stream((audio[i:i + chunk] for i in range(0, len(audio), chunk)), config, heard,
                              SimpleNamespace(load_model=lambda: None),
                              classifier=SilenceGate(SileroClassifier(config.vad_warmup_frames)))
    return [(round(s.start_time, 1), round(s.end_time, 1)) for s in result.segments]


def segments_of(model, audio, options, seed=SEED) -> list:
    import ctranslate2

    ctranslate2.set_random_seed(seed)
    return [{"text": s.text.strip(), "no_speech_prob": s.no_speech_prob, "avg_logprob": s.avg_logprob,
             "compression_ratio": s.compression_ratio, "temperature": s.temperature}
            for s in model.transcribe(audio, **options)[0]]


def hallucination(args) -> None:
    from faster_whisper.transcribe import get_compression_ratio

    deadline = time.time() + args.timeout
    silence = np.zeros(STT_SAMPLE_RATE, np.float32)
    speech = load_audio(speech_items(MANIFEST)[-1]["path"])         # ends with 1s of silence
    noises = non_speech_inputs()
    vad = {}
    print("== VAD on non-speech: max speech probability / utterances in the live path")
    for name, audio in noises:
        probs = SileroClassifier(baseline_config().vad_warmup_frames).speech_probs(audio[:len(audio) // 512 * 512])
        vad[name] = {"max_prob": float(np.max(probs)), "alone": live_utterances(np.concatenate([audio, silence])),
                     # right after real speech: does the noise start or stretch an utterance?
                     "after_speech": live_utterances(np.concatenate([speech[:-STT_SAMPLE_RATE], audio, silence])),
                     "speech_end": (len(speech) - STT_SAMPLE_RATE) / STT_SAMPLE_RATE}
        v = vad[name]
        print(f"{name:12} max prob {v['max_prob']:.2f} | alone {v['alone']} | "
              f"after speech (speech ends {v['speech_end']:.1f}s) {v['after_speech']}")

    model = load_probed_model()[0]
    modes = {"fallback": variant_options("baseline"), "temp-zero": variant_options("temp-zero")}
    inputs = [("non-speech", name, audio) for name, audio in noises]
    for manifest, snrs in ((MANIFEST, SNRS), (NEGATIVE_MANIFEST, NEGATIVE_SNRS)):
        for snr in snrs:
            inputs += [("speech", f"{item['id']} snr={snr}", audio)
                       for item, audio in utterances_of(speech_items(manifest), snr)]
    records, complete = [], True
    for kind, name, audio in inputs:
        if time.time() > deadline:
            complete = False
            break
        for mode, options in modes.items():
            records.append({"kind": kind, "input": name, "mode": mode,
                            "segments": segments_of(model, audio, options)})
    print(f"\n== non-speech sent straight to STT (complete: {complete})")
    for r in records:
        if r["kind"] == "non-speech":
            shown = [f"{s['text'][:40]!r} nsp={s['no_speech_prob']:.2f} logp={s['avg_logprob']:.2f} "
                     f"cr={s['compression_ratio']:.2f} t={s['temperature']:.1f}" for s in r["segments"]]
            print(f"{r['input']:12} {r['mode']:9} {shown or '(no output)'}")
    for mode in modes:
        print(f"\n== filters on {mode}: non-speech outputs removed / speech utterances damaged")
        rows = [r for r in records if r["mode"] == mode]
        noisy = [r for r in rows if r["kind"] == "non-speech" and r["segments"]]
        spoken = [r for r in rows if r["kind"] == "speech"]
        for label, rule in FILTERS.items():
            removed = [r["input"] for r in noisy if all(rule(s) for s in r["segments"])]
            damaged = [r["input"] for r in spoken if any(rule(s) for s in r["segments"])]
            print(f"{label:24} removed {len(removed)}/{len(noisy)} {removed} | "
                  f"damaged {len(damaged)}/{len(spoken)} {damaged}")
        parts = [s for r in spoken for s in r["segments"]]
        print(f"speech ranges: nsp max {max(s['no_speech_prob'] for s in parts):.2f}, "
              f"logp min {min(s['avg_logprob'] for s in parts):.2f}, "
              f"cr max {max(s['compression_ratio'] for s in parts):.2f}")
    print("\n== fallback with other seeds (sampled retries differ per run)")
    seeds = {}
    for name, audio in noises:
        seeds[name] = [" ".join(s["text"] for s in segments_of(model, audio, modes["fallback"], seed))[:40]
                       for seed in range(5)]
        if any(seeds[name]):
            print(f"{name:12} {seeds[name]}")
    print("\n== compression ratio of real-looking repeated callouts (text only)")
    ratios = {text: get_compression_ratio(text) for text in CALLOUTS}
    for text, ratio in ratios.items():
        print(f"{ratio:5.2f} {text}")
    output = RESULTS / f"hallucination-{time.strftime('%Y%m%d-%H%M%S')}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"complete": complete, "vad": vad, "records": records,
                                  "fallback_seeds": seeds, "callout_ratios": ratios},
                                 ensure_ascii=False, indent=1), "utf-8")
    print(f"\nreport: {output}")


# --- sweep: one variable at a time, each setting in a fresh process ------------------------------

def sweep_child(name, round_no, outfile) -> None:
    import ctranslate2

    spec = SWEEP[name]
    ctranslate2.set_random_seed(round_no)
    config = baseline_config(spec.get("beam", 1))
    items = speech_items(MANIFEST)
    recognizer, effective = build_recognizer(config, spec.get("threads"), spec.get("overrides", {}))
    loaded = memory_mb()
    recognizer.transcribe_audio(np.zeros(STT_SAMPLE_RATE, np.float32), label="warmup")
    recognizer.diagnostics.clear()
    result = {"name": name, "options": effective, "threads": spec.get("threads"),
              "references": {i["id"]: i["reference"] for i in items}, "conditions": {}}
    silent = SimpleNamespace(translate=lambda text: SimpleNamespace(text="", elapsed_seconds=0.0))

    def measure(key, **kw):
        wall, cpu = time.perf_counter(), time.process_time()
        records = run_isolated(items, config, recognizer, silent, **kw)
        result["conditions"][key] = {"records": records, "wall": time.perf_counter() - wall,
                                     "cpu": time.process_time() - cpu}

    for snr in SNRS:
        measure("clean" if snr is None else f"snr{snr}", repeat=1, snr_db=snr)
    peak = memory_mb()
    result["memory_loaded_mb"] = loaded[0] if loaded else None
    result["memory_peak_mb"] = peak[1] if peak else None
    if name in REVERSE_CONFIGS:
        measure("reverse", repeat=2, reverse=True)
    Path(outfile).write_text(json.dumps(result, ensure_ascii=False, default=str), "utf-8")


def sweep(args) -> None:
    folder = RESULTS / f"sweep-{time.strftime('%Y%m%d-%H%M%S')}"
    folder.mkdir(parents=True)
    for round_no in range(1, args.rounds + 1):
        names = args.configs if round_no % 2 else args.configs[::-1]    # offsets slow drift
        for name in names:
            command = [sys.executable, __file__, "child", name, str(round_no),
                       str(folder / f"{name}.r{round_no}.json")]
            begin = time.time()
            try:
                done = subprocess.run(command, timeout=args.timeout, capture_output=True,
                                      text=True, errors="replace")
                status = "ok" if done.returncode == 0 else "FAILED " + done.stderr[-800:]
            except subprocess.TimeoutExpired:
                status = "TIMEOUT"
            print(f"r{round_no} {name}: {status} ({time.time() - begin:.0f}s)", flush=True)
    report(folder)


def report(folder) -> None:
    for name in SWEEP:
        runs = [json.loads(p.read_text("utf-8")) for p in sorted(Path(folder).glob(f"{name}.r*.json"))]
        if not runs:
            continue
        pairs, by_condition, rounds, normal, reverse = [], {}, [], [], []
        retries, wall, cpu = 0, 0.0, 0.0
        for run in runs:
            mine = []
            for key, condition in run["conditions"].items():
                if key == "reverse":
                    reverse += [r for r in condition["records"] if "stt" in r]
                    continue
                wall, cpu = wall + condition["wall"], cpu + condition["cpu"]
                for r in condition["records"]:
                    if "stt" in r:
                        mine.append(r["stt"])
                        retries += r["diagnostics"]["fallback_attempts"]
                for item, reference in run["references"].items():
                    heard = " ".join(r["en"] for r in condition["records"] if r["item"] == item)
                    pairs.append((reference, heard))
                    by_condition.setdefault(key, []).append((reference, heard))
            normal += mine
            rounds.append(np.mean(mine))
        s = score(pairs)
        memory = [r["memory_peak_mb"] for r in runs if r.get("memory_peak_mb")]
        print(f"{name:15} WER {100 * s['wer']:.1f}% ("
              + "/".join(f"{100 * score(p)['wer']:.1f}" for p in by_condition.values())
              + f") terms {s['term_hits']}/{s['terms']} inserted {s['inserted_prompt_words']} | "
              f"{timing(normal)} per round {' '.join(f'{v:.2f}' for v in rounds)} | "
              f"retries {retries} | cores {cpu / wall:.2f} | peak {max(memory, default=0):.0f} MB")
        if reverse:
            extra = [r["diagnostics"]["fallback_attempts"] for r in reverse]
            print(f"{'':15} reverse: {timing([r['stt'] for r in reverse])} "
                  f"retried {sum(x > 0 for x in extra)} extra decodes {sum(extra)}")


# --- paired: latency of settings that need a fair side-by-side measurement -----------------------

def paired(args) -> None:
    deadline = time.time() + args.timeout
    model, probe = load_probed_model()
    items = speech_items(MANIFEST)
    inputs = [audio for snr in (None, 10) for _, audio in utterances_of(items, snr)]
    times = {name: [] for name in PAIRED}
    for index, audio in enumerate(inputs * 2):
        if time.time() > deadline:
            print("stopped at the time limit")
            break
        for name, result in run_variants(model, probe, audio, PAIRED, index).items():
            times[name].append(result["seconds"])
    base = np.array(times["baseline"])
    for name, values in times.items():
        print(f"{name:15} {timing(values)} median ratio to baseline {np.median(values / base):.2f}")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="STT setting experiments")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, limit in (("compare", 540), ("hallucination", 400), ("sweep", 300), ("paired", 400)):
        sub = commands.add_parser(name)
        sub.add_argument("--timeout", type=int, default=limit,
                         help="seconds (sweep: per setting process)")
        if name == "sweep":
            sub.add_argument("--rounds", type=int, default=2)
            sub.add_argument("--configs", nargs="+", choices=SWEEP, default=list(SWEEP))
    commands.add_parser("report").add_argument("folder", type=Path)
    child = commands.add_parser("child")           # used internally by sweep
    child.add_argument("name", choices=SWEEP)
    child.add_argument("round", type=int)
    child.add_argument("outfile")
    args = parser.parse_args(argv)
    os.environ["HF_HUB_OFFLINE"] = "1"             # never download during an experiment
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    if args.command == "report":
        args.folder = args.folder.resolve()
    os.chdir(ROOT)                                 # model and audio paths are repository-relative
    if args.command == "child":
        sweep_child(args.name, args.round, args.outfile)
    elif args.command == "report":
        report(args.folder)
    else:
        {"compare": compare, "hallucination": hallucination, "sweep": sweep,
         "paired": paired}[args.command](args)


if __name__ == "__main__":
    main()
