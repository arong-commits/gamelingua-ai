"""Real device test: plays a WAV on the speakers and translates it through WASAPI loopback.

Runs only on Windows with GAMELINGUA_TEST_AUDIO=1, GAMELINGUA_TEST_WAV and
GAMELINGUA_TEST_MT_MODEL set (it makes sound). The whole run is limited to 60 seconds.
"""
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT_SECONDS = 60
WAV = os.environ.get("GAMELINGUA_TEST_WAV")
MODEL = os.environ.get("GAMELINGUA_TEST_MT_MODEL")

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        sys.platform != "win32" or os.environ.get("GAMELINGUA_TEST_AUDIO") != "1"
        or not WAV or not MODEL,
        reason="real audio test: Windows, GAMELINGUA_TEST_AUDIO=1, _WAV and _MT_MODEL needed"),
]


def kill_tree(pid):
    # /T: the venv python.exe starts a child process that would otherwise keep running
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=10)


def test_system_audio_is_translated():
    import winsound

    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONIOENCODING="utf-8",
               HF_HUB_OFFLINE="1")
    process = subprocess.Popen(
        [sys.executable, "-u", "-m", "gamelingua.integration.live_cli",
         "--seconds", "14", "--model-dir", MODEL],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace")
    timed_out = threading.Event()

    def expire():
        timed_out.set()
        kill_tree(process.pid)   # closes the pipe, so the read loop below ends

    watchdog = threading.Timer(TIMEOUT_SECONDS, expire)
    watchdog.start()
    lines = []
    try:
        for line in process.stdout:
            lines.append(line)
            print(line, end="")   # shown with `pytest -s`; nothing is written to a file
            if line.startswith("listening"):
                winsound.PlaySound(str(Path(WAV).resolve()),
                                   winsound.SND_FILENAME | winsound.SND_ASYNC)
        process.wait(timeout=10)
    finally:
        watchdog.cancel()
        if process.poll() is None:
            kill_tree(process.pid)
    output = "".join(lines)
    assert not timed_out.is_set(), f"no exit within {TIMEOUT_SECONDS}s"
    assert process.returncode == 0
    assert "KO: " in output and "lost utterances 0" in output
