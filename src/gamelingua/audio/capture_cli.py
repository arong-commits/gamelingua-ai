"""Check WASAPI loopback capture of the system audio output (Windows).

Usage:
    python -m gamelingua.audio.capture_cli --list
    python -m gamelingua.audio.capture_cli [--device 10] [--seconds 10] [--save out.wav]

--seconds 0 captures until Ctrl+C. Audio is saved only when --save is given.
"""
import argparse
import signal
import sys
import threading
import time
import wave

import numpy as np

from gamelingua.audio.capture import CaptureError, LoopbackCapture, list_loopback_devices
from gamelingua.audio.preprocess import STT_SAMPLE_RATE
from gamelingua.config import load_config
from gamelingua.utils.logger import setup_logging


def memory_mb():
    """Return (current, peak) working set of this process in MB, or None outside Windows."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                "PagefileUsage", "PeakPagefileUsage")]

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    counters = Counters(cb=ctypes.sizeof(Counters))
    if not kernel32.K32GetProcessMemoryInfo(kernel32.GetCurrentProcess(),
                                            ctypes.byref(counters), counters.cb):
        return None
    return counters.WorkingSetSize / 2**20, counters.PeakWorkingSetSize / 2**20


def _dbfs(peak: float) -> str:
    return f"{20 * np.log10(peak):6.1f} dBFS" if peak > 0 else "  -inf dBFS"


def _capture(args, config, stop) -> int:
    out_file = wav = None
    try:
        with LoopbackCapture(config, args.device) as capture:
            if args.save:   # "x": never overwrite an existing file
                out_file = open(args.save, "xb")
                wav = wave.open(out_file, "wb")
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(STT_SAMPLE_RATE)
            print(f"capturing [{capture.device.index}] {capture.device.name} "
                  f"({capture.device.sample_rate} Hz -> {STT_SAMPLE_RATE} Hz mono). "
                  "Press Ctrl+C to stop.", flush=True)
            memory_start = memory_mb()
            wall, cpu = time.monotonic(), time.process_time()
            samples, second_peak, total_peak = 0, 0.0, 0.0
            try:
                for chunk in capture.chunks(args.seconds or None, stop):
                    if wav:
                        wav.writeframes((np.clip(chunk, -1, 1) * 32767).astype("<i2").tobytes())
                    peak = float(np.max(np.abs(chunk)))
                    second_peak, total_peak = max(second_peak, peak), max(total_peak, peak)
                    before, samples = samples, samples + len(chunk)
                    if samples // STT_SAMPLE_RATE > before // STT_SAMPLE_RATE:
                        state = "silence (no data)" if capture.is_silent else "receiving audio"
                        print(f"  {samples // STT_SAMPLE_RATE:4d}s  peak {_dbfs(second_peak)}  "
                              f"{state}", flush=True)
                        second_peak = 0.0
            finally:
                wall, cpu = time.monotonic() - wall, time.process_time() - cpu
                s = capture.stats
                print(f"audio: {samples / STT_SAMPLE_RATE:.2f}s in {wall:.2f}s, "
                      f"peak {_dbfs(total_peak).strip()}, chunks {s.chunks_out}")
                print(f"blocks: received {s.blocks_received}, dropped {s.blocks_dropped} "
                      f"({s.lost_seconds:.2f}s lost), driver overflows {s.input_overflows}")
                print(f"time axis: silence filled {s.silence_seconds:.2f}s, "
                      f"late overlap {s.overlap_seconds:.3f}s, skipped {s.skipped_seconds:.2f}s")
                usage = f"cpu: {100 * cpu / max(wall, 1e-9):.1f}% of one core"
                memory = memory_mb()
                if memory and memory_start:
                    usage += (f"; memory: start {memory_start[0]:.1f} MB, end {memory[0]:.1f} MB, "
                              f"peak {memory[1]:.1f} MB")
                print(usage)
    finally:
        if wav:
            wav.close()
        if out_file:
            out_file.close()
            print(f"saved: {args.save}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="WASAPI loopback capture check")
    parser.add_argument("--list", action="store_true", help="list output (loopback) devices")
    parser.add_argument("--device", help="device index or part of its name (default: default output)")
    parser.add_argument("--seconds", type=float, default=10.0, help="0 = until Ctrl+C")
    parser.add_argument("--save", metavar="WAV", help="save the 16kHz mono audio to a new WAV file")
    parser.add_argument("--config", help="path to a JSON config file")
    args = parser.parse_args(argv)
    if args.seconds < 0:
        parser.error("--seconds must be >= 0")
    try:
        config = load_config(args.config)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    setup_logging(config.log_dir, config.log_level)

    # Ctrl+C only sets a flag, so the capture loop can stop and clean up normally.
    stop = threading.Event()
    names = [n for n in ("SIGINT", "SIGBREAK") if hasattr(signal, n)]
    previous = {n: signal.signal(getattr(signal, n), lambda *_: stop.set()) for n in names}
    try:
        if args.list:
            for d in list_loopback_devices():
                mark = "*" if d.is_default else " "
                print(f"{mark} [{d.index}] {d.name}  ({d.sample_rate} Hz, {d.channels} ch)")
            return 0
        return _capture(args, config, stop)
    except (CaptureError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        for name, handler in previous.items():
            signal.signal(getattr(signal, name), handler)


if __name__ == "__main__":
    sys.exit(main())
