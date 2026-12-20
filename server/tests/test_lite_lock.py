import json
from pathlib import Path

from server.services.filelock import file_lock


def test_file_lock_uses_sidecar_and_serializes_json(tmp_path):
    auth = tmp_path / 'account.json'
    auth.write_text(json.dumps({'auth': {'refreshToken': 'old'}}), encoding='utf-8')
    with file_lock(auth):
        assert (tmp_path / 'account.json.lock').exists()
        payload = json.loads(auth.read_text(encoding='utf-8'))
        payload['auth']['accessToken'] = 'new'
        auth.write_text(json.dumps(payload), encoding='utf-8')
    assert json.loads(auth.read_text(encoding='utf-8'))['auth']['accessToken'] == 'new'
