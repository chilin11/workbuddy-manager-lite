import asyncio
import fcntl
import json
import multiprocessing
import os
import time
from pathlib import Path
from unittest import mock

from server import config
from server.services.filelock import async_file_lock, file_lock, lock_file_path
from server.services import tencent


def test_file_lock_uses_external_sidecar_and_is_reentrant(tmp_path):
    auth_dir = tmp_path / 'auths'
    auth_dir.mkdir()
    auth = auth_dir / 'workbuddy-u1.json'
    auth.write_text(json.dumps({'auth': {'refreshToken': 'old'}}), encoding='utf-8')
    with file_lock(auth):
        assert lock_file_path(auth).exists()
        assert [p.name for p in auth_dir.iterdir()] == ['workbuddy-u1.json']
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
    auth_dir = tmp_path / 'auths'
    auth_dir.mkdir()
    auth = auth_dir / 'workbuddy-u1.json'
    auth.write_text('{}', encoding='utf-8')
    ctx = multiprocessing.get_context('spawn')
    ready, release = ctx.Queue(), ctx.Queue()
    process = ctx.Process(target=_hold_lock, args=(str(auth), ready, release))
    process.start()
    assert ready.get(timeout=5) is True
    fd = os.open(lock_file_path(auth), os.O_CREAT | os.O_RDWR, 0o600)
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


def test_async_file_lock_works(tmp_path):
    auth_dir = tmp_path / 'auths'
    auth_dir.mkdir()
    auth = auth_dir / 'workbuddy-u1.json'
    auth.write_text('{}', encoding='utf-8')

    async def _run():
        async with async_file_lock(auth):
            assert lock_file_path(auth).exists()

    asyncio.run(_run())


def test_atomic_auth_write_is_private_in_lite_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'WB_LITE_MODE', True)
    auth = tmp_path / 'workbuddy-u1.json'
    tencent._atomic_write_json(auth, {'auth': {'accessToken': 'a'}})
    assert auth.stat().st_mode & 0o777 == 0o600


def test_safe_refresh_token_preserves_device_token_proxy_and_adopts_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'WB_LITE_MODE', True)
    auth_dir = tmp_path / 'auths'
    auth_dir.mkdir()
    name = 'workbuddy-u1.json'
    path = auth_dir / name
    path.write_text(json.dumps({
        'auth': {'accessToken': 'at1', 'refreshToken': 'rt1', 'expiresAt': 100, 'realm': 'global'},
        'account': {'uid': 'u1'},
        'device_token': 'dt-secret-device',
        'proxy': 'http://127.0.0.1:9999',
    }), encoding='utf-8')

    captured = {}

    async def fake_refresh(payload):
        captured.update(payload)
        return True, '刷新成功', {'access_token': 'at2', 'refresh_token': 'rt2', 'expires_at': 200}

    with mock.patch.object(tencent, 'refresh_token', side_effect=fake_refresh):
        ok, _msg, fields = asyncio.run(tencent.safe_refresh_token(name, auth_dir, {
            'refresh_token': 'rt1',
            'uid': 'u1',
            '_risk_auth_dir': str(auth_dir),
        }))
    assert ok is True
    assert captured['device_token'] == 'dt-secret-device'
    assert captured['proxy'] == 'http://127.0.0.1:9999'
    assert fields['refresh_token'] == 'rt2'
    saved = json.loads(path.read_text(encoding='utf-8'))
    assert saved['auth']['refreshToken'] == 'rt2'
    assert saved['device_token'] == 'dt-secret-device'
    assert saved['proxy'] == 'http://127.0.0.1:9999'
    assert path.stat().st_mode & 0o777 == 0o600

    # If caller passes stale rt1 when disk already has rt2, skip remote refresh.
    with mock.patch.object(tencent, 'refresh_token', side_effect=AssertionError('should not call remote')):
        ok2, _msg2, fields2 = asyncio.run(tencent.safe_refresh_token(name, auth_dir, {
            'refresh_token': 'rt1',
            'uid': 'u1',
        }))
    assert ok2 is True
    assert fields2['refresh_token'] == 'rt2'


def test_checkin_headers_omit_fake_device_headers_in_lite_mode(monkeypatch):
    from server.services import realm
    monkeypatch.setattr(config, 'WB_LITE_MODE', True)
    headers = realm.checkin_headers('global', {
        'access_token': 'at',
        'uid': 'u-global-1',
        'domain': 'www.workbuddy.ai',
    })
    assert 'X-Machine-ID' not in headers
    assert 'X-Session-ID' not in headers
    assert 'X-Device-Token' not in headers


def test_release_does_not_suspend(tmp_path):
    async def run():
        async with async_file_lock(tmp_path / 'auths' / 'workbuddy-test.json'):
            pass

    with mock.patch.object(asyncio, 'to_thread', wraps=asyncio.to_thread) as worker:
        asyncio.run(run())
    assert worker.await_count == 1


def test_rotation_write_failure_is_reported_without_leaking_secrets(tmp_path, monkeypatch, caplog):
    name = 'workbuddy-test.json'
    fields = {'refresh_token': 'synthetic-rotated-value'}
    monkeypatch.setattr(tencent, 'refresh_token', mock.AsyncMock(return_value=(True, 'ok', fields)))
    monkeypatch.setattr(tencent, 'update_auth_tokens', mock.Mock(side_effect=OSError(fields['refresh_token'])))
    auth_dir = tmp_path / 'auths'
    auth_dir.mkdir()
    (auth_dir / name).write_text(json.dumps({'auth': {'refreshToken': 'old'}}))
    ok, message, unsaved = asyncio.run(tencent.safe_refresh_token(name, auth_dir, {'refresh_token': 'old'}))
    assert not ok and unsaved == fields
    assert '写入账号文件失败' in message and '写入账号文件失败' in caplog.text
    assert fields['refresh_token'] not in message + caplog.text
