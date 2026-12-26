import socket
import struct
from pathlib import Path

from grok_spot.netstatus import lan_status, parse_default_gateway, parse_default_route_iface


ROUTE_WLAN0 = """\
Iface	Destination	Gateway 	Flags	RefCnt	Use	Metric	Mask		MTU	Window	IRTT
wlan0	00000000	0101A8C0	0003	0	0	0	00000000	0	0	0
wlan0	00A8A8C0	00000000	0001	0	0	0	00FFFFFF	0	0	0
"""


def _fake_sysfs(tmp_path: Path, *ifaces: str) -> Path:
    root = tmp_path / "sys" / "class" / "net"
    for name in ifaces:
        iface = root / name
        iface.mkdir(parents=True)
        (iface / "operstate").write_text("up\n", encoding="utf-8")
    return root


def _ioctl_for(mapping: dict[str, str]):
    def ioctl_fn(_cmd: int, pack: bytes) -> bytes:
        name = pack.split(b"\x00", 1)[0].decode("ascii")
        addr = mapping.get(name)
        if not addr:
            raise OSError("no address")
        return b"\x00" * 20 + socket.inet_aton(addr)

    return ioctl_fn


def test_parse_proc_net_route() -> None:
    assert parse_default_route_iface(ROUTE_WLAN0) == "wlan0"
    assert parse_default_gateway(ROUTE_WLAN0) == "192.168.1.1"


def test_lan_status_uses_wlan0_ioctl_not_udp_fallback(tmp_path: Path) -> None:
    sys_root = _fake_sysfs(tmp_path, "lo", "wlan0")
    route = tmp_path / "route"
    route.write_text(ROUTE_WLAN0, encoding="utf-8")
    status = lan_status(
        sys_class_net=sys_root,
        proc_net_route=route,
        ioctl_fn=_ioctl_for({"wlan0": "192.168.1.238"}),
    )
    assert status.online is True
    assert status.iface == "wlan0"
    assert status.ipv4 == "192.168.1.238"
    assert status.wifi == "192.168.1.238"
    assert status.source == "ioctl"
    assert status.wifi != "offline"


def test_lan_status_prefers_rfc1918_wlan_over_public(tmp_path: Path) -> None:
    sys_root = _fake_sysfs(tmp_path, "eth0", "wlan0")
    route = tmp_path / "route"
    route.write_text(ROUTE_WLAN0, encoding="utf-8")
    status = lan_status(
        sys_class_net=sys_root,
        proc_net_route=route,
        ioctl_fn=_ioctl_for({"eth0": "8.8.8.8", "wlan0": "10.0.0.9"}),
    )
    assert status.wifi == "10.0.0.9"
    assert status.iface == "wlan0"


def test_lan_status_offline_when_no_ipv4(tmp_path: Path) -> None:
    sys_root = _fake_sysfs(tmp_path, "wlan0")
    route = tmp_path / "route"
    route.write_text("Iface\tDestination\tGateway\n", encoding="utf-8")
    status = lan_status(
        sys_class_net=sys_root,
        proc_net_route=route,
        ioctl_fn=_ioctl_for({}),
        allow_udp_fallback=False,
    )
    assert status.online is False
    assert status.wifi == "offline"


def test_rfc1918_little_endian_gateway_pack() -> None:
    raw = int("0101A8C0", 16)
    assert socket.inet_ntoa(struct.pack("<I", raw)) == "192.168.1.1"
