from types import SimpleNamespace

import pytest

from rsrc import proc


def test_interrupt_kills_and_reaps_subprocess_group(monkeypatch):
    events = []

    def communicate(*, timeout=None):
        events.append(("communicate", timeout))
        if timeout is not None:
            raise KeyboardInterrupt
        return "", ""

    child = SimpleNamespace(pid=123, communicate=communicate,
                            stdout=SimpleNamespace(close=lambda: events.append(("close", "stdout"))),
                            stderr=SimpleNamespace(close=lambda: events.append(("close", "stderr"))),
                            wait=lambda: events.append(("wait",)))
    monkeypatch.setattr(proc.subprocess, "Popen", lambda *args, **kwargs: child)
    monkeypatch.setattr(proc, "WINDOWS", False)  # the POSIX path, on any OS
    monkeypatch.setattr(proc.signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(proc.os, "killpg", lambda pid, signal: events.append(("killpg", pid, signal)), raising=False)

    with pytest.raises(KeyboardInterrupt):
        proc.run(["test-command"], 10)
    assert events == [("communicate", 10), ("killpg", child.pid, proc.signal.SIGKILL), ("close", "stdout"),
                      ("close", "stderr"), ("wait",)]
