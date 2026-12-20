import json
import multiprocessing
import os
import time
from pathlib import Path

from server.services.filelock import file_lock
from server.services.tencent import _atomic_write_json


def test_file_lock_uses_sidecar_and_serializes_json(tmp_path):
    auth = tmp_path / 'account.json'
    auth.write_text(json.dumps({'auth': {'refreshToken': 'old'}}), encoding='utf-8')
    with file_lock(auth):
        assert (tmp_path / 'account.json.lock').exists()
        payload = json.loads(auth.read_text(encoding='utf-8'))
        payload['auth']['accessToken'] = 'new'
        with file_lock(auth):
            auth.write_text(json.dumps(payload), encoding='utf-8')
    assert json.loads(auth.read_text(encoding='utf-8'))['auth']['accessToken'] == 'new'


def _hold_lock(path: str, ready, release):
    with file_lock(Path(path)):
        ready.put(True)
        release.get()


def test_file_lock_is_cross_process_exclusive(tmp_path):
    auth = tmp_path / 'account.json'
    auth.write_text('{}', encoding='utf-8')
    ctx = multiprocessing.get_context('spawn')
    ready, release = ctx.Queue(), ctx.Queue()
    process = ctx.Process(target=_hold_lock, args=(str(auth), ready, release))
    process.start()
    assert ready.get(timeout=5) is True
    fd = os.open(str(auth) + '.lock', os.O_CREAT | os.O_RDWR, 0o600)
    import fcntl
    start = time.monotonic()
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        blocked = True
    else:
        blocked = False
        fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)
    release.put(True)
    process.join(timeout=5)
    assert blocked and process.exitcode == 0
    assert time.monotonic() >= start


def test_atomic_auth_write_is_private(tmp_path):
    auth = tmp_path / 'account.json'
    _atomic_write_json(auth, {'auth': {'accessToken': 'a'}})
    assert auth.stat().st_mode & 0o777 == 0o600
