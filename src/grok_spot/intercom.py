"""Local LAN peer discovery, Drop In / intercom, and nearest-device wake arbitration.

Several Grok Spots on one Wi-Fi / mesh advertise themselves with UDP JSON
beacons (not a proprietary mesh protocol). Drop In is a signaling handshake
over the companion HTTP port plus optional PCM frames. Nearest-device
arbitration lets the Spot that heard the wake word loudest take the session.
"""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from grok_spot.pqe import PQEProvider, UnconfiguredProvider, wrap

logger = logging.getLogger("grok_spot.intercom")

DEFAULT_GROUP = "239.255.87.42"
DEFAULT_PORT = 8744
BEACON_INTERVAL = 2.0
STALE_AFTER = 8.0
ARBITRATION_WINDOW = 0.35


def _now() -> float:
    return time.monotonic()


@dataclass
class Peer:
    peer_id: str
    hostname: str
    ip: str
    http_port: int = 8742
    intercom_port: int = DEFAULT_PORT
    audio_energy: float = 0.0
    last_wake: float = 0.0
    last_seen: float = field(default_factory=_now)
    role: str = "spot"
    capabilities: list[str] = field(default_factory=lambda: ["drop-in", "wake-arbiter"])

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.peer_id,
            "hostname": self.hostname,
            "ip": self.ip,
            "http_port": self.http_port,
            "intercom_port": self.intercom_port,
            "audio_energy": self.audio_energy,
            "last_wake": self.last_wake,
            "age_s": round(_now() - self.last_seen, 2),
            "role": self.role,
            "capabilities": list(self.capabilities),
        }


@dataclass
class DropInInvite:
    invite_id: str
    from_id: str
    to_id: str | None
    status: str  # pending | accepted | declined | ended
    created_at: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return {
            "invite_id": self.invite_id,
            "from_id": self.from_id,
            "to_id": self.to_id,
            "status": self.status,
            "created_at": self.created_at,
        }


class WakeArbiter:
    """Highest mic energy in a short window wins. Ties break by peer_id."""

    def __init__(self, local_id: str, *, window: float = ARBITRATION_WINDOW):
        self.local_id = local_id
        self.window = window
        self._lock = threading.Lock()
        self._claims: dict[str, tuple[float, float]] = {}  # id -> (energy, ts)

    def claim(self, peer_id: str, energy: float, ts: float | None = None) -> None:
        with self._lock:
            self._claims[peer_id] = (float(energy), ts if ts is not None else _now())

    def winner(self, local_energy: float, *, now: float | None = None) -> str:
        t = now if now is not None else _now()
        self.claim(self.local_id, local_energy, t)
        with self._lock:
            live = {
                peer_id: (energy, ts)
                for peer_id, (energy, ts) in self._claims.items()
                if t - ts <= self.window
            }
        if not live:
            return self.local_id
        # Highest energy; stable tie-break on id so two Spots don't both answer.
        best_energy = max(item[0] for item in live.values())
        winners = [peer_id for peer_id, (energy, _) in live.items() if energy == best_energy]
        return sorted(winners)[0]

    def should_take(self, local_energy: float, *, now: float | None = None) -> bool:
        return self.winner(local_energy, now=now) == self.local_id


class IntercomMesh:
    def __init__(
        self,
        *,
        hostname: str = "grok-spot",
        http_port: int = 8742,
        group: str = DEFAULT_GROUP,
        port: int = DEFAULT_PORT,
        peer_id: str | None = None,
        enabled: bool = True,
        pqe: PQEProvider | None = None,
        sock: socket.socket | None = None,
    ):
        self.hostname = hostname
        self.http_port = http_port
        self.group = group
        self.port = port
        self.peer_id = peer_id or uuid.uuid4().hex[:12]
        self.enabled = enabled
        self.pqe = pqe or UnconfiguredProvider()
        self.audio_energy = 0.0
        self.last_wake = 0.0
        self.arbiter = WakeArbiter(self.peer_id)
        self._lock = threading.Lock()
        self._peers: dict[str, Peer] = {}
        self._invites: dict[str, DropInInvite] = {}
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._sock = sock
        self.on_invite: Callable[[DropInInvite], None] | None = None

    def local_peer(self, ip: str = "127.0.0.1") -> Peer:
        return Peer(
            peer_id=self.peer_id,
            hostname=self.hostname,
            ip=ip,
            http_port=self.http_port,
            intercom_port=self.port,
            audio_energy=self.audio_energy,
            last_wake=self.last_wake,
        )

    def beacon_payload(self, ip: str = "0.0.0.0") -> dict[str, Any]:
        peer = self.local_peer(ip)
        return {"type": "grok-spot-beacon", "v": 1, **peer.as_dict()}

    def ingest_beacon(self, payload: dict[str, Any], addr: tuple[str, int] | None = None) -> Peer | None:
        if str(payload.get("type") or "") not in {"grok-spot-beacon", "wake-claim"}:
            return None
        peer_id = str(payload.get("id") or "")
        if not peer_id or peer_id == self.peer_id:
            if payload.get("type") == "wake-claim" and peer_id and peer_id != self.peer_id:
                self.arbiter.claim(peer_id, float(payload.get("audio_energy") or 0))
            return None
        ip = str(payload.get("ip") or (addr[0] if addr else ""))
        peer = Peer(
            peer_id=peer_id,
            hostname=str(payload.get("hostname") or peer_id),
            ip=ip,
            http_port=int(payload.get("http_port") or 8742),
            intercom_port=int(payload.get("intercom_port") or self.port),
            audio_energy=float(payload.get("audio_energy") or 0),
            last_wake=float(payload.get("last_wake") or 0),
            role=str(payload.get("role") or "spot"),
            capabilities=list(payload.get("capabilities") or ["drop-in", "wake-arbiter"]),
        )
        with self._lock:
            self._peers[peer_id] = peer
        if payload.get("type") == "wake-claim":
            self.arbiter.claim(peer_id, peer.audio_energy)
        return peer

    def peers(self) -> list[Peer]:
        cutoff = _now() - STALE_AFTER
        with self._lock:
            live = [peer for peer in self._peers.values() if peer.last_seen >= cutoff]
            self._peers = {peer.peer_id: peer for peer in live}
        return sorted(live, key=lambda p: p.hostname)

    def nearest(self) -> Peer | None:
        """Peer with the highest recent audio energy (proxy for closeness)."""
        ranked = sorted(self.peers(), key=lambda p: p.audio_energy, reverse=True)
        return ranked[0] if ranked else None

    def invite(self, to_id: str | None = None) -> DropInInvite:
        invite = DropInInvite(
            invite_id=uuid.uuid4().hex[:10],
            from_id=self.peer_id,
            to_id=to_id,
            status="pending",
        )
        with self._lock:
            self._invites[invite.invite_id] = invite
        if self.on_invite:
            try:
                self.on_invite(invite)
            except Exception:
                logger.debug("intercom on_invite failed", exc_info=True)
        return invite

    def handle_invite(self, payload: dict[str, Any]) -> DropInInvite:
        invite_id = str(payload.get("invite_id") or uuid.uuid4().hex[:10])
        with self._lock:
            invite = self._invites.get(invite_id)
            if invite is None:
                invite = DropInInvite(
                    invite_id=invite_id,
                    from_id=str(payload.get("from_id") or ""),
                    to_id=str(payload.get("to_id") or self.peer_id),
                    status=str(payload.get("status") or "pending"),
                )
                self._invites[invite_id] = invite
            if payload.get("status"):
                invite.status = str(payload["status"])
        return invite

    def wrap_frame(self, recipient_public_key: bytes, pcm16: bytes) -> bytes:
        """Encrypt a Drop In audio frame if a PQE provider is available."""
        if not self.pqe.available():
            return pcm16
        return wrap(self.pqe, recipient_public_key, pcm16, aad=b"grok-spot/intercom")

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "peer_id": self.peer_id,
            "hostname": self.hostname,
            "group": self.group,
            "port": self.port,
            "peers": [peer.as_dict() for peer in self.peers()],
            "invites": [inv.as_dict() for inv in list(self._invites.values())[-8:]],
            "pqe": {
                "name": getattr(self.pqe, "name", ""),
                "available": bool(self.pqe.available()),
                "post_quantum": bool(getattr(self.pqe, "post_quantum", False)),
            },
        }

    def start(self) -> None:
        if not self.enabled:
            return
        if self._sock is None:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("", self.port))
                sock.settimeout(0.4)
                try:
                    sock.setsockopt(
                        socket.IPPROTO_IP,
                        socket.IP_ADD_MEMBERSHIP,
                        socket.inet_aton(self.group) + socket.inet_aton("0.0.0.0"),
                    )
                except OSError:
                    logger.info("intercom multicast join failed; unicast beacons still work")
                self._sock = sock
            except OSError as exc:
                logger.warning("intercom socket not started: %s", exc)
                return
        tx = threading.Thread(target=self._beacon_loop, name="grok-spot-intercom-tx", daemon=True)
        rx = threading.Thread(target=self._listen_loop, name="grok-spot-intercom-rx", daemon=True)
        self._threads = [tx, rx]
        tx.start()
        rx.start()

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass

    def _beacon_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop.is_set():
            payload = json.dumps(self.beacon_payload()).encode("utf-8")
            try:
                sock.sendto(payload, (self.group, self.port))
            except OSError:
                logger.debug("intercom beacon send failed", exc_info=True)
            self._stop.wait(BEACON_INTERVAL)

    def _listen_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(4096)
            except (TimeoutError, socket.timeout, OSError):
                continue
            try:
                payload = json.loads(data.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(payload, dict):
                self.ingest_beacon(payload, addr)
