import ipaddress

from server import config
from server.routers.auth import healthz
from server.routers.lite import network


def test_network_payload_is_local_and_has_expected_shape(monkeypatch):
    monkeypatch.setattr(config, 'HOST', '0.0.0.0')
    monkeypatch.setattr(config, 'PORT', 7864)
    payload = network({'username': 'admin'})
    assert payload['listen_host'] == '0.0.0.0'
    assert payload['port'] == 7864
    assert payload['lan_enabled'] is True
    for url in payload['lan_urls']:
        address = url.removeprefix('http://').rsplit(':', 1)[0]
        assert ipaddress.ip_address(address).is_private


def test_network_disabled_for_loopback(monkeypatch):
    monkeypatch.setattr(config, 'HOST', '127.0.0.1')
    payload = network({'username': 'admin'})
    assert payload == {
        'listen_host': '127.0.0.1',
        'port': config.PORT,
        'lan_enabled': False,
        'lan_urls': [],
    }


def test_health_default_realm_only_in_lite(monkeypatch):
    monkeypatch.setattr(config, 'WB_LITE_MODE', True)
    assert healthz()['default_realm'] == 'global'
    monkeypatch.setattr(config, 'WB_LITE_MODE', False)
    assert 'default_realm' not in healthz()
