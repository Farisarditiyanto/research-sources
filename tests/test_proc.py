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
    monkeypatch.setattr(proc, "_Job", lambda child: None)
    monkeypatch.setattr(proc, "_kill", lambda child, job: events.append(("kill", child.pid)))

    with pytest.raises(KeyboardInterrupt):
        proc.run(["test-command"], 10)
    assert events == [("communicate", 10), ("kill", child.pid), ("close", "stdout"),
                      ("close", "stderr"), ("wait",)]
