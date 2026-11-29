"""Behaviour that must hold on Windows as well as POSIX: pipes, text encoding and the browser lock."""
import io
import json
import subprocess
import sys
import time

import pytest

from rsrc import cli, proc
from rsrc.channels.x import browser


def child(code):
    return subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def test_threaded_reader_returns_both_streams_as_utf8():
    out, err = proc._communicate_threads(
        child("import sys; sys.stdout.buffer.write('caf\\u00e9 \\u2713\\r\\n'.encode()); sys.stderr.write('warn')"),
        10, 1024)
    assert (out, err) == ("café ✓\n", "warn")


def test_threaded_reader_stops_one_byte_past_the_limit():
    c = child("import sys; sys.stdout.write('x' * 5000); sys.stdout.flush(); import time; time.sleep(5)")
    with pytest.raises(proc.Overflow):
        proc._communicate_threads(c, 10, 100)
    c.kill()
    c.communicate()


def test_threaded_reader_times_out_on_a_silent_child():
    c = child("import time; time.sleep(5)")
    with pytest.raises(subprocess.TimeoutExpired):
        proc._communicate_threads(c, 0.3, 100)
    c.kill()
    c.communicate()


def test_run_kills_a_child_past_its_timeout():
    with pytest.raises(proc.Timeout):
        proc.run([sys.executable, "-c", "import time; time.sleep(5)"], 0.5)


def test_run_decodes_text_output_as_utf8_whatever_the_locale():
    result = proc.run([sys.executable, "-c", "import sys; sys.stdout.buffer.write('\\u00fc\\u4e2d'.encode())"], 10)
    assert result.stdout == "ü中"


@pytest.mark.parametrize("child_waits", [True, False])
@pytest.mark.parametrize("stdout_limit", [None, 1000])
def test_a_timeout_also_ends_a_grandchild_holding_the_pipes(child_waits, stdout_limit, tmp_path):
    marker = tmp_path / "grandchild-lived"
    grandchild = f"import time; time.sleep(2); open({str(marker)!r}, 'w').close(); time.sleep(30)"
    code = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {grandchild!r}])"
    if child_waits:
        code += "; import time; time.sleep(30)"
    started = time.monotonic()
    with pytest.raises(proc.Timeout):
        proc.run([sys.executable, "-c", code], 1, stdout_limit=stdout_limit)
    assert time.monotonic() - started < 10
    time.sleep(max(0.0, started + 3 - time.monotonic()))  # past the moment a live grandchild writes
    assert not marker.exists()


def test_envelope_is_utf8_even_when_stdout_is_a_legacy_codepage(monkeypatch):
    raw = io.BytesIO()
    stdout = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stdout)
    cli.print_envelope({"text": "中文 ✓"})
    assert json.loads(raw.getvalue().decode("utf-8")) == {"text": "中文 ✓"}


def test_browser_lock_refuses_a_second_holder(tmp_path):
    path = tmp_path / "x-browser.lock"
    with path.open("a") as first, path.open("a") as second:
        browser._lock(first)
        with pytest.raises((BlockingIOError, PermissionError)):
            browser._lock(second)
