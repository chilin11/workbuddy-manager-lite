"""Small local-network discovery endpoint for the Lite console."""
from __future__ import annotations

import ipaddress
import socket

from fastapi import APIRouter, Depends

from .. import config, security

router = APIRouter(prefix="/api/lite", tags=["lite"])


def _private_ipv4_addresses() -> list[str]:
    addresses: set[str] = set()
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        infos = []
    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.IPv4Address(address)
        except ipaddress.AddressValueError:
            continue
        if ip.is_private and not ip.is_loopback and not ip.is_link_local:
            addresses.add(str(ip))
    if not addresses:
        # Hostname resolution is often loopback-only on macOS. A UDP connect
        # discovers the route without sending packets or exposing credentials.
        for target in (("192.0.2.1", 9), ("8.8.8.8", 53)):
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sock.connect(target)
                address = sock.getsockname()[0]
                ip = ipaddress.IPv4Address(address)
                if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                    addresses.add(str(ip))
            except OSError:
                pass
            finally:
                sock.close()
            if addresses:
                break
    return sorted(addresses, key=lambda value: tuple(int(part) for part in value.split(".")))


@router.get("/network")
def network(user: dict = Depends(security.require_session_admin)) -> dict:
    """Return LAN URLs only to an authenticated administrator."""
    host = config.HOST
    lan_enabled = host not in {"127.0.0.1", "localhost", "::1"}
    port = config.PORT
    urls = [f"http://{address}:{port}" for address in _private_ipv4_addresses()] if lan_enabled else []
    return {
        "listen_host": host,
        "port": port,
        "lan_enabled": lan_enabled,
        "lan_urls": urls,
    }
