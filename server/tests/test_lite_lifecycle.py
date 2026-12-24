import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock

from server import config
from server.routers import settings
from server.services import realm, wb2api


def test_lite_headers_by_realm(monkeypatch):
    monkeypatch.setattr(config, 'WB_LITE_MODE', True)
    monkeypatch.setattr(realm, '_read_upstream_sec', lambda: {})
    monkeypatch.setattr(realm.sys, 'platform', 'darwin')
    for region, version in [('global', '5.12.5'), ('cn', '5.13.1')]:
        for headers in (realm.headers(region), realm.billing_headers(region)):
            assert version in headers['User-Agent']
            assert not {'Origin', 'Referer', 'Accept-Language', 'X-Requested-With'} & headers.keys()
        assert version in realm.cli_ua(region)
        assert realm.attribution_headers(region)['X-IDE-Version'] == version
        assert version in realm.checkin_headers(region)['User-Agent']
    h = realm.checkin_headers('global')
    assert h['X-Client-Platform'] == 'macos'
    assert 'Macintosh; Intel Mac OS X' in h['User-Agent'] and 'Electron/' in h['User-Agent']


def test_native_reload_does_not_depend_on_docker(monkeypatch):
    monkeypatch.setattr(config, 'WB2API_MODE', 'native')
    monkeypatch.setattr(settings.wb2api, 'save_upstream_config', lambda body: {})
    monkeypatch.setattr(settings.reload, 'request_restart', lambda: True)
    monkeypatch.setattr(settings.updater, 'can_control_docker', lambda: False)
    monkeypatch.setattr(settings.security, 'audit', mock.Mock())
    monkeypatch.setattr(settings, 'client_ip', lambda request: '127.0.0.1')
    result = asyncio.run(settings.save_upstream({}, mock.Mock(), {}))
    assert result['reload_scheduled'] and 'reload_hint' not in result


def _script(root: Path, name: str) -> Path:
    dest = root / 'scripts' / name
    dest.parent.mkdir(exist_ok=True)
    shutil.copy(config.ROOT / 'scripts' / name, dest)
    return dest


def _executable(path: Path, command: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('#!/bin/sh\n' + command + '\n')
    path.chmod(0o700)


def test_start_migrates_only_missing_settings_from_foreign_cwd(tmp_path, monkeypatch):
    start = _script(tmp_path, 'start_wb2api.sh')
    stop = _script(tmp_path, 'stop_wb2api.sh')
    _executable(tmp_path / 'bin/wb2api', 'exit 0')
    env = {'PATH': os.environ['PATH'], 'WB_UPSTREAM_CONFIG': './upstream/config.json',
           'WB_DATA_DIR': './data', 'WB_UPSTREAM_LOGDIR': './upstream/data'}

    def launch():
        return subprocess.run([start], cwd=start.parent, env=env, capture_output=True,
                              text=True, check=True, timeout=10)

    launch()
    path = tmp_path / 'upstream/config.json'
    fresh = json.loads(path.read_text())
    assert fresh['schedule']['activity_enabled'] is False
    assert (tmp_path / 'data/wb2api.pid').exists()
    assert not (start.parent / 'data').exists()
    monkeypatch.setattr(config, 'ROOT', tmp_path)
    monkeypatch.setattr(config, 'WB2API_MODE', 'native')
    monkeypatch.setattr(config, 'WB_LITE_MODE', True)
    monkeypatch.setattr(config, 'UPSTREAM_CONFIG', path)
    assert wb2api.upstream_state_file() == tmp_path / 'upstream/data/state.json'
    old = {'listen': '127.0.0.1:8877', 'api_key': 'local-test', 'upstream': {'tls_mimic': False},
           'features': {'restriction_breaker_sec': 0}, 'schedule': {'activity_enabled': True}}
    path.write_text(json.dumps(old))
    assert 'chat_profile' in launch().stderr
    new = json.loads(path.read_text())
    assert new == {**old, 'upstream': {'tls_mimic': False, 'chat_profile': 'dsh5125',
                                      'device_headers': 'off', 'http2': False},
                   'features': {'restriction_breaker_sec': 0, 'account_scoped_sessions': True}}
    assert path.stat().st_mode & 0o777 == 0o600
    assert not launch().stderr
    # Missing schedule section must backfill schedule.activity_enabled=False.
    minimal = {'listen': '127.0.0.1:8877', 'api_key': 'local-test'}
    path.write_text(json.dumps(minimal))
    stderr = launch().stderr
    assert 'schedule.activity_enabled' in stderr
    migrated = json.loads(path.read_text())
    assert migrated['listen'] == '127.0.0.1:8877'
    assert migrated['api_key'] == 'local-test'
    assert migrated['schedule']['activity_enabled'] is False
    assert migrated['upstream']['chat_profile'] == 'dsh5125'
    assert migrated['upstream']['tls_mimic'] is True
    assert path.stat().st_mode & 0o777 == 0o600
    pidfile = tmp_path / 'data/wb2api.pid'
    pidfile.write_text('stale')
    subprocess.run([stop], cwd=stop.parent, env=env, check=True, timeout=10)
    assert not pidfile.exists()


def test_lite_without_env_exports_local_paths(tmp_path):
    start = _script(tmp_path, 'start_lite.sh')
    for name in ('start_wb2api.sh', 'stop_wb2api.sh'):
        _executable(start.parent / name, 'exit 0')
    _executable(tmp_path / '.venv/bin/python', 'printf "%s\\n" "$@"; env')
    out = subprocess.check_output([start], cwd=start.parent, text=True, env={'PATH': os.environ['PATH']})
    assert '--env-file\n/dev/null\n' in out
    assert 'WB_LITE_MODE=true' in out
    for key, path in [('WB_AUTH_DIR', 'upstream/auths'), ('WB_UPSTREAM_CONFIG', 'upstream/config.json'),
                      ('WB2API_START_SCRIPT', 'scripts/start_wb2api.sh'),
                      ('WB2API_STOP_SCRIPT', 'scripts/stop_wb2api.sh')]:
        assert f'{key}={tmp_path / path}\n' in out
