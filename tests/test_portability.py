"""Behaviour that must hold on Windows as well as POSIX: text encoding and the browser lock."""
import io
import json
import sys

import pytest

from rsrc import cli
from rsrc.channels.x import browser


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
