"""Per-auth-file thread and cross-process locking."""
from __future__ import annotations

import asyncio
import fcntl
import os
import threading
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

_LOCKS: dict[str, threading.RLock] = {}
_STATES: dict[tuple[int, str], tuple[int, int]] = {}
_GUARD = threading.Lock()


def _target(path: Path) -> Path:
    return Path(os.path.realpath(os.fspath(path)))


def _lock_state(target: Path) -> threading.RLock:
    key = str(target)
    with _GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


@contextmanager
def file_lock(path: Path):
    """Re-entrant thread lock plus one sidecar flock per real auth path."""
    target = _target(path)
    lock = _lock_state(target)
    key = (threading.get_ident(), str(target))
    with lock:
        depth, fd = _STATES.get(key, (0, -1))
        if depth == 0:
            lock_path = Path(f"{target}.lock")
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            os.fchmod(fd, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
        _STATES[key] = (depth + 1, fd)
        try:
            yield
        finally:
            depth, fd = _STATES[key]
            if depth == 1:
                del _STATES[key]
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
            else:
                _STATES[key] = (depth - 1, fd)


@asynccontextmanager
async def async_file_lock(path: Path):
    """Acquire flock in a worker thread so an asyncio loop never blocks."""
    target = _target(path)

    def acquire() -> int:
        lock_path = Path(f"{target}.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        os.fchmod(fd, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except BaseException:
            os.close(fd)
            raise
        return fd

    fd = await asyncio.to_thread(acquire)
    try:
        yield
    finally:
        await asyncio.to_thread(lambda: (fcntl.flock(fd, fcntl.LOCK_UN), os.close(fd)))
