"""Subprocess runner: argv list, no shell, captured output, hard timeout.

Channels call `(ctx.runner or proc.run)(argv, timeout)`; tests inject a fake runner.
Nothing here logs argv or output, so a backend's credentials never reach our stderr.
"""

import contextlib
import io
import os
import selectors
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

# Runs under `file_limit`: sets the limit on itself, then becomes the real program.
_FILE_LIMIT = ("import os, resource, sys; n = int(sys.argv[1]); "
               "resource.setrlimit(resource.RLIMIT_FSIZE, (n, n)); os.execvp(sys.argv[2], sys.argv[2:])")
WINDOWS = os.name == "nt"
# Windows does not break a blocking wait for Ctrl+C, so waits there run in slices this long.
_SLICE = 0.1


@dataclass(frozen=True)
class Result:
    code: int
    stdout: str
    stderr: str


class Missing(Exception):
    """The executable was not found."""


class Timeout(Exception):
    """The process ran past its timeout and was killed."""


class Overflow(Exception):
    """The process printed more than `stdout_limit` bytes and was killed."""


def run(argv: list[str], timeout: float, *, env: dict | None = None, cwd: str | None = None,
        stdout_limit: int | None = None, file_limit: int | None = None) -> Result:
    """`env` replaces the child's whole environment when given; `cwd` sets its working directory.

    The child runs in its own session, so a timeout kills its whole process group: wrappers such
    as `uv run` do not pass SIGKILL on, and their children would otherwise outlive us. On Windows a
    job object holds the child and everything it starts, and a timeout terminates the job.

    `stdout_limit`: stdout is read up to that many bytes; one byte more kills the group and raises
    Overflow. `file_limit`: no file the child writes can grow past that many bytes (RLIMIT_FSIZE,
    for a download whose server states no size). Both are off by default. Windows has no
    RLIMIT_FSIZE, so there `file_limit` only checks that the program exists; callers also check the
    finished file's size.

    Text is decoded as UTF-8 whatever the locale, with undecodable bytes replaced."""
    name, argv = argv[0], list(argv)
    if file_limit is not None:
        # The wrapper always starts, so a missing program has to be found here.
        if shutil.which(name, path=None if env is None else env.get("PATH", "")) is None:
            raise Missing(f"{name} not found")
        if not WINDOWS:
            argv = [sys.executable, "-c", _FILE_LIMIT, str(file_limit), *argv]
    text = {"encoding": "utf-8", "errors": "replace"} if stdout_limit is None else {}
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
    try:
        child = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=cwd,
                                 **text, **group)
    except FileNotFoundError as e:
        raise Missing(f"{name} not found") from e
    job = _Job(child) if WINDOWS else None
    try:
        if stdout_limit is None:
            stdout, stderr = _communicate_text(child, timeout) if WINDOWS else child.communicate(timeout=timeout)
        else:
            stdout, stderr = _communicate(child, timeout, stdout_limit)
    except (subprocess.TimeoutExpired, Overflow, KeyboardInterrupt) as e:
        _kill(child, job)
        child.stdout.close()
        child.stderr.close()
        child.wait()
        if isinstance(e, (Overflow, KeyboardInterrupt)):
            raise
        raise Timeout(f"{name} timed out after {timeout:g} s") from e
    finally:
        if job:
            job.close()
    return Result(child.returncode, stdout or "", stderr or "")


def _kill(child: subprocess.Popen, job: "_Job | None") -> None:
    if not WINDOWS:
        with contextlib.suppress(ProcessLookupError):  # the whole group already exited
            os.killpg(child.pid, signal.SIGKILL)
        return
    if not job.terminate():
        # No job could be made: taskkill /T still reaches the children of a live wrapper.
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10)
    with contextlib.suppress(OSError):
        child.kill()


class _Job:
    """Windows: a job object that holds the child and every process it starts, so a timeout also
    ends a grandchild that holds the pipes after the child has exited (taskkill /T cannot find it
    then). Closing the last handle kills whatever is left (JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)."""

    def __init__(self, child: subprocess.Popen):
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [("user_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                        ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t), ("processes", wintypes.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
                        ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t),
                        ("peak_job", ctypes.c_size_t)]

        kernel = self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        kernel.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.handle = kernel.CreateJobObjectW(None, None)
        if not self.handle:
            return
        info = Extended()
        info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not (kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info))
                and kernel.AssignProcessToJobObject(self.handle, int(child._handle))):
            self.close()

    def terminate(self) -> bool:
        return bool(self.handle) and bool(self.kernel.TerminateJobObject(self.handle, 1))

    def close(self) -> None:
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def _communicate(child: subprocess.Popen, timeout: float, stdout_limit: int) -> tuple[str, str]:
    """`child.communicate(timeout)` for binary pipes, except that stdout past the limit raises Overflow."""
    if WINDOWS:
        return _communicate_threads(child, timeout, stdout_limit)
    deadline = time.monotonic() + timeout
    stdout, stderr = bytearray(), bytearray()

    def expired() -> subprocess.TimeoutExpired:
        return subprocess.TimeoutExpired(child.args, timeout)

    with selectors.DefaultSelector() as selector:
        selector.register(child.stdout, selectors.EVENT_READ, stdout)
        selector.register(child.stderr, selectors.EVENT_READ, stderr)
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise expired()
            for key, _ in selector.select(remaining):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                key.data.extend(chunk)
                if len(stdout) > stdout_limit:
                    raise Overflow(f"more than {stdout_limit} bytes on stdout")
    try:
        child.wait(max(0.0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        raise expired() from None
    child.stdout.close()
    child.stderr.close()
    return _text(stdout), _text(stderr)


def _communicate_text(child: subprocess.Popen, timeout: float) -> tuple[str, str]:
    """`child.communicate(timeout)` in slices, so Ctrl+C on Windows lands within one slice."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            return child.communicate(timeout=min(_SLICE, max(0.0, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(child.args, timeout) from None


def _communicate_threads(child: subprocess.Popen, timeout: float, stdout_limit: int) -> tuple[str, str]:
    """`_communicate` for Windows, where selectors cannot wait on pipes: one reader thread per stream.
    The stdout reader stops one chunk past the limit, so joining it first never waits past that.
    Joins run in slices so that Ctrl+C lands."""
    deadline = time.monotonic() + timeout
    stdout, stderr = bytearray(), bytearray()

    def drain(stream, buffer, limit):
        while len(buffer) <= limit and (chunk := stream.read1(65536)):
            buffer.extend(chunk)

    readers = [threading.Thread(target=drain, args=(child.stdout, stdout, stdout_limit), daemon=True),
               threading.Thread(target=drain, args=(child.stderr, stderr, float("inf")), daemon=True)]
    for reader in readers:
        reader.start()
    for reader in readers:
        while reader.is_alive() and (remaining := deadline - time.monotonic()) > 0:
            reader.join(min(_SLICE, remaining))
        if len(stdout) > stdout_limit:
            raise Overflow(f"more than {stdout_limit} bytes on stdout")
        if reader.is_alive():
            raise subprocess.TimeoutExpired(child.args, timeout)
    try:
        child.wait(max(0.0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        raise subprocess.TimeoutExpired(child.args, timeout) from None
    child.stdout.close()
    child.stderr.close()
    return _text(stdout), _text(stderr)


def _text(data: bytearray) -> str:
    """Bytes decoded as the text pipes in `run` decode them: UTF-8, universal newlines."""
    return io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", errors="replace").read()
