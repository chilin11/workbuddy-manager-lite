"""Per-auth-file thread and cross-process locking."""
from __future__ import annotations

import asyncio
import fcntl
import hashlib
import os
import threading
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

_LOCKS: dict[str, threading.RLock] = {}
_STATES: dict[tuple[int, str], tuple[int, int]] = {}
_GUARD = threading.Lock()


def _target(path: Path) -> Path:
    return Path(os.path.realpath(os.fspath(path)))


def lock_file_path(path: Path) -> Path:
    """Deterministic sidecar lock path outside auth_dir, matching Go wb2api."""
    target = _target(path)
    uid = os.getuid() if hasattr(os, 'getuid') else 0
    digest = hashlib.sha256(os.fsencode(os.fspath(target))).hexdigest()[:16]
    lock_dir = target.parent.parent / f'.wb-auth-locks-{uid}'
    return lock_dir / f'{digest}-{target.name}.lock'


def _open_and_lock(target: Path) -> int:
    lock_path = lock_file_path(target)
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
    except BaseException:
        os.close(fd)
        raise
    return fd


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
            fd = _open_and_lock(target)
        _STATES[key] = (depth + 1, fd)
        try:
            yield
        finally:
            depth, fd = _STATES[key]
            if depth == 1:
                del _STATES[key]
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)
            else:
                _STATES[key] = (depth - 1, fd)


@asynccontextmanager
async def async_file_lock(path: Path):
    """Acquire flock in a worker thread so an asyncio loop never blocks."""
    target = _target(path)
    fd = await asyncio.to_thread(_open_and_lock, target)
    try:
        yield
    finally:
        def _release() -> None:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

        await asyncio.to_thread(_release)
