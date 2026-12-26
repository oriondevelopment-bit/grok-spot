from pathlib import Path

from grok_spot.firewall import (
    DEFAULT_BLOCK_SUFFIXES,
    FirewallEngine,
    FirewallPolicy,
    privacy_badge_label,
    privacy_badge_subtitle,
)
from grok_spot.spot_settings import MAIN_HITS, hit_test


def test_amazon_blocked_and_grok_allowed() -> None:
    policy = FirewallPolicy.from_config({"enabled": True, "mode": "dry-run"})
    assert policy.classify_host("alexa.amazon.com") == "block"
    assert policy.classify_host("device-metrics-us.amazon.com") == "block"
    assert policy.classify_host("api.amazon.com") == "block"
    assert policy.classify_host("api.grok.com") == "allow"
    assert policy.classify_host("x.ai") == "allow"
    assert policy.classify_host("pool.ntp.org") == "allow"
    assert policy.classify_host("192.168.1.8") == "allow"
    assert policy.classify_host("homeassistant.local") == "allow"
    assert policy.amazon_would_be_blocked() is True
    assert policy.grok_would_be_allowed() is True
    assert ".amazon.com" in DEFAULT_BLOCK_SUFFIXES


def test_firewall_disabled_hides_amazon_badge() -> None:
    policy = FirewallPolicy.from_config({"enabled": False})
    assert policy.amazon_would_be_blocked() is False
    engine = FirewallEngine(policy, offline_mesh=False)
    status = engine.status(runner=lambda *a, **k: type("R", (), {"returncode": 1})())
    assert status.amazon_blocked is False
    assert privacy_badge_label(amazon_blocked=False, offline_mesh=False) is None


def test_offline_mesh_badge_wins() -> None:
    assert privacy_badge_label(amazon_blocked=True, offline_mesh=True) == "OFFLINE MESH"
    assert privacy_badge_label(amazon_blocked=True, offline_mesh=False) == "LOCAL ONLY"
    assert privacy_badge_subtitle("LOCAL ONLY") == "Cloud-Disconnected Mode"
    assert privacy_badge_subtitle("OFFLINE MESH") == "Local-Only Mode"


def test_firewall_plan_is_isolated_table() -> None:
    plan = "\n".join(FirewallEngine().plan())
    assert "inet grok_spot" in plan
    assert "flush table inet filter" not in plan
    assert "tcp dport { 8742, 8743 } accept" in plan
    for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"):
        assert cidr in plan


def test_firewall_status_badge_is_local_only() -> None:
    engine = FirewallEngine(FirewallPolicy.from_config({"enabled": True, "mode": "dry-run"}))
    status = engine.status(runner=lambda *a, **k: type("R", (), {"returncode": 1})())
    payload = status.as_dict()
    assert payload["badge"] == "LOCAL ONLY"
    assert payload["local_only"] is True
    assert payload["amazon_blocked"] is True
    assert payload["badge_subtitle"] == "Cloud-Disconnected Mode"
    helper = Path(__file__).resolve().parents[1] / "os" / "firewall" / "grok-spot-firewall.sh"
    text = helper.read_text(encoding="utf-8")
    assert "tcp dport 8742 accept" in text
    assert "tcp dport 8743 accept" in text
    assert "192.168.0.0/16" in text
    assert "10.0.0.0/8" in text
    assert "172.16.0.0/12" in text


def test_live_main_hitboxes_unchanged() -> None:
    assert MAIN_HITS["vol_down"] == (68, 128, 166, 184)
    assert MAIN_HITS["back"] == (0, 336, 479, 479)
    assert hit_test("main", 100, 150) == "vol_down"
    assert hit_test("more", 100, 360) == "memory"
    assert hit_test("more", 360, 360) == "firewall"
    assert hit_test("more", 240, 360) == "back"
