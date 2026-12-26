"""LAN / Wi-Fi IPv4 detection for Companion ``wifi`` status.

Built for the Echo Spot Alpine chroot: no ``iwgetid``, no ``nmcli``. Reads
``/sys/class/net``, ``/proc/net/route``, and ``SIOCGIFADDR``. A UDP connect to
1.1.1.1 is only a last resort — it is what previously reported ``offline``
inside the chroot even when ``wlan0`` already had an RFC1918 address.
"""

from __future__ import annotations

import fcntl
import socket
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

SIOCGIFADDR = 0x8915
SYS_CLASS_NET = Path("/sys/class/net")
PROC_NET_ROUTE = Path("/proc/net/route")

# Prefer the Spot's Wi-Fi NIC, then any default-route iface.
WIFI_IFACE_NAMES = ("wlan0", "wlan1", "wlp0s", "mlan0")
SKIP_IFACES = {"lo", "sit0", "dummy0", "teql0", "ip6tnl0"}


def _is_rfc1918(addr: str) -> bool:
    try:
        parts = [int(p) for p in addr.split(".")]
    except ValueError:
        return False
    if len(parts) != 4:
        return False
    a, b = parts[0], parts[1]
    return a == 10 or a == 192 and b == 168 or a == 172 and 16 <= b <= 31


def parse_default_route_iface(text: str) -> str | None:
    """Return the interface that owns the IPv4 default route (destination 0.0.0.0)."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    for line in lines[1:]:
        parts = line.split()
        if len(parts) < 4:
            continue
        iface, destination = parts[0], parts[1]
        if destination == "00000000" and iface not in SKIP_IFACES:
            return iface
    return None


def parse_default_gateway(text: str) -> str | None:
    lines = [line for line in text.splitlines() if line.strip()]
    for line in lines[1:]:
        parts = line.split()
        if len(parts) < 3:
            continue
        if parts[1] == "00000000" and parts[2] != "00000000":
            raw = int(parts[2], 16)
            return socket.inet_ntoa(struct.pack("<I", raw))
    return None


def list_ifaces(sys_class_net: Path = SYS_CLASS_NET) -> list[str]:
    try:
        names = [p.name for p in sys_class_net.iterdir() if p.is_dir()]
    except OSError:
        return []
    return [name for name in names if name not in SKIP_IFACES]


def operstate(iface: str, *, sys_class_net: Path = SYS_CLASS_NET) -> str:
    path = sys_class_net / iface / "operstate"
    try:
        return path.read_text(encoding="utf-8").strip().lower()
    except OSError:
        return "unknown"


def ipv4_via_ioctl(iface: str, *, ioctl_fn: Callable[..., bytes] | None = None) -> str | None:
    pack = struct.pack("256s", iface.encode("ascii")[:15])
    try:
        if ioctl_fn is not None:
            raw = ioctl_fn(SIOCGIFADDR, pack)
        else:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                raw = fcntl.ioctl(sock.fileno(), SIOCGIFADDR, pack)
            finally:
                sock.close()
    except OSError:
        return None
    try:
        return socket.inet_ntoa(raw[20:24])
    except (OSError, struct.error, IndexError, ValueError):
        return None


def ipv4_via_gateway_connect(gateway: str) -> str | None:
    """Bind a UDP socket toward the default gateway — no packets need to be sent."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.3)
        sock.connect((gateway, 80))
        ip = sock.getsockname()[0]
        sock.close()
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        return None
    return None


@dataclass
class LanStatus:
    online: bool
    iface: str | None = None
    ipv4: str | None = None
    operstate: str | None = None
    source: str = "none"
    wifi: str = "offline"
    extra: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return self.wifi

    def as_dict(self) -> dict:
        return {
            "online": self.online,
            "iface": self.iface,
            "ipv4": self.ipv4,
            "operstate": self.operstate,
            "source": self.source,
            "wifi": self.wifi,
            **self.extra,
        }


def _pick_iface(ifaces: Iterable[str], default_iface: str | None) -> list[str]:
    names = list(ifaces)
    ordered: list[str] = []
    for preferred in WIFI_IFACE_NAMES:
        for name in names:
            if name == preferred or name.startswith(preferred):
                if name not in ordered:
                    ordered.append(name)
    if default_iface and default_iface not in ordered:
        ordered.append(default_iface)
    for name in names:
        if name not in ordered:
            ordered.append(name)
    return ordered


def lan_status(
    *,
    sys_class_net: Path | None = None,
    proc_net_route: Path | None = None,
    ioctl_fn: Callable[..., bytes] | None = None,
    allow_udp_fallback: bool = True,
) -> LanStatus:
    """Return Companion-ready LAN status. ``wifi`` is the IPv4 string or ``offline``."""
    net_root = sys_class_net if sys_class_net is not None else SYS_CLASS_NET
    route_path = proc_net_route if proc_net_route is not None else PROC_NET_ROUTE
    route_text = ""
    try:
        route_text = route_path.read_text(encoding="utf-8")
    except OSError:
        route_text = ""
    default_iface = parse_default_route_iface(route_text)
    gateway = parse_default_gateway(route_text)
    ifaces = _pick_iface(list_ifaces(net_root), default_iface)

    fallback: LanStatus | None = None
    for iface in ifaces:
        state = operstate(iface, sys_class_net=net_root)
        addr = ipv4_via_ioctl(iface, ioctl_fn=ioctl_fn)
        if addr and not addr.startswith("127."):
            found = LanStatus(
                online=True,
                iface=iface,
                ipv4=addr,
                operstate=state,
                source="ioctl",
                wifi=addr,
            )
            if _is_rfc1918(addr) or iface.startswith("wlan"):
                return found
            fallback = fallback or found
    if fallback:
        return fallback

    if gateway:
        addr = ipv4_via_gateway_connect(gateway)
        if addr:
            return LanStatus(
                online=True,
                iface=default_iface,
                ipv4=addr,
                operstate=operstate(default_iface, sys_class_net=net_root) if default_iface else None,
                source="default-route",
                wifi=addr,
            )

    # Last resort: public UDP connect. Often fails in a locked-down chroot even
    # when wlan0 is up, which is why ioctl/sysfs run first.
    if allow_udp_fallback:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.3)
            sock.connect(("1.1.1.1", 80))
            ip = sock.getsockname()[0]
            sock.close()
            if ip and not ip.startswith("127."):
                return LanStatus(
                    online=True,
                    iface=default_iface,
                    ipv4=ip,
                    source="udp-fallback",
                    wifi=ip,
                )
        except OSError:
            pass

    return LanStatus(
        online=False,
        iface=default_iface or (ifaces[0] if ifaces else None),
        operstate=operstate(ifaces[0], sys_class_net=net_root) if ifaces else None,
        source="none",
        wifi="offline",
    )


def lan_label() -> str:
    return lan_status().wifi
