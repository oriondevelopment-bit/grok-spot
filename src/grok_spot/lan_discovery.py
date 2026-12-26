"""Best-effort LAN discovery for Home Assistant, MQTT, and Matter/_hap hosts."""

from __future__ import annotations

import socket
from typing import Any

from grok_spot.smarthome import SmartDevice

SSDP_ADDR = ("239.255.255.250", 1900)
SSDP_MX = 1
SSDP_ST = "ssdp:all"


def ssdp_search(
    *,
    timeout: float = 1.5,
    sock: socket.socket | None = None,
    recv: Any | None = None,
) -> list[dict[str, str]]:
    """Send a single M-SEARCH and parse responses. Safe to mock in tests."""
    payload = (
        "M-SEARCH * HTTP/1.1\r\n"
        f"HOST: {SSDP_ADDR[0]}:{SSDP_ADDR[1]}\r\n"
        'MAN: "ssdp:discover"\r\n'
        f"MX: {SSDP_MX}\r\n"
        f"ST: {SSDP_ST}\r\n"
        "\r\n"
    ).encode("ascii")
    owned = sock is None
    if sock is None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.settimeout(timeout)
    results: list[dict[str, str]] = []
    try:
        sock.sendto(payload, SSDP_ADDR)
        deadline_reads = 8
        for _ in range(deadline_reads):
            try:
                data, addr = recv() if recv is not None else sock.recvfrom(65535)
            except (TimeoutError, socket.timeout, BlockingIOError, OSError):
                break
            headers = _parse_ssdp(data.decode("utf-8", errors="replace"))
            headers["peer"] = f"{addr[0]}:{addr[1]}"
            results.append(headers)
    finally:
        if owned:
            sock.close()
    return results


def _parse_ssdp(text: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in text.split("\r\n"):
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        headers[key.strip().lower()] = value.strip()
    return headers


def devices_from_ssdp(responses: list[dict[str, str]]) -> list[SmartDevice]:
    devices: list[SmartDevice] = []
    seen: set[str] = set()
    for item in responses:
        server = (item.get("server") or item.get("st") or "").lower()
        usn = item.get("usn") or item.get("location") or item.get("peer") or ""
        if usn in seen:
            continue
        seen.add(usn)
        kind = "sensor"
        name = usn
        if "homeassistant" in server or "home-assistant" in server:
            name = "Home Assistant"
        elif "hue" in server or "lighting" in server:
            kind = "light"
            name = "LAN light"
        elif "matter" in server:
            kind = "sensor"
            name = "Matter bridge"
        devices.append(
            SmartDevice(
                device_id=f"lan:{usn}",
                name=name,
                kind=kind,
                source="lan",
                state="discovered",
                attributes={"server": item.get("server"), "location": item.get("location")},
            )
        )
    return devices


def browse_mdns_targets() -> list[str]:
    """Service types a NOIC / smart-home LAN might advertise. Zeroconf is optional."""
    return [
        "_home-assistant._tcp.local.",
        "_hap._tcp.local.",
        "_matter._tcp.local.",
        "_mqtt._tcp.local.",
        "_noic-mesh._tcp.local.",
        "_grok-spot._tcp.local.",
    ]
