"""Main grok-spot daemon: idle locally, open a paid realtime session on wake."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from grok_spot.audio import AudioConfig, AudioIO, NullAudioIO, rms_level
from grok_spot.bundle import export_bundle, import_bundle
from grok_spot.chime import synthesize_chime
from grok_spot.companion import CompanionHub, CompanionServer, CompanionStep
from grok_spot.config import AppConfig, normalize_voice
from grok_spot.firewall import FirewallEngine, FirewallPolicy, privacy_badge_label, privacy_badge_subtitle
from grok_spot.hardware import build_hardware
from grok_spot.homeassistant import HomeAssistantClient
from grok_spot.intercom import IntercomMesh
from grok_spot.memory import MemoryStore
from grok_spot.memory_md import viewer_lines
from grok_spot.mesh import build_mesh_provider
from grok_spot.netstatus import lan_status
from grok_spot.mqtt_bridge import MQTTBridge
from grok_spot.offline import ConnectivityMonitor, OfflineManager, OfflineTTS
from grok_spot.persona import build_system_prompt, load_persona, resolve_voice
from grok_spot.pqe import build_provider as build_pqe_provider
from grok_spot.pqe import provider_status
from grok_spot.realtime import RealtimeClient, SessionState
from grok_spot.smarthome import SmartHomeController
from grok_spot.spot_settings import persist_settings
from grok_spot.tasks import TaskEngine, TaskScheduler
from grok_spot.tools import ToolRegistry
from grok_spot.ui import HeadlessUI, RoundUI
from grok_spot.usage import UsageTracker
from grok_spot.wake import KeyboardWakeDetector, build_wake_detector
from grok_spot.webui import WebUIContext
from grok_spot.wyoming import WyomingSatellite, resolve_wake_models

logger = logging.getLogger("grok_spot.daemon")


class GrokSpotDaemon:
    def __init__(self, config: AppConfig, *, use_null_audio: bool = False):
        self.config = config
        self.memory = MemoryStore(config.db_path, markdown_path=config.memory_markdown_path)
        self.tasks = TaskEngine(config.db_path)
        self.persona = load_persona(config.persona_name)
        self.voice = resolve_voice(self.persona, config.configured_voice)
        self.language = config.language
        ha = None
        if config.ha_enabled and config.ha_url and config.ha_token:
            ha = HomeAssistantClient(
                config.ha_url,
                config.ha_token,
                timeout=float(config.section("home_assistant").get("timeout_seconds") or 8),
            )
        self.ha = ha
        self.mqtt: MQTTBridge | None = None
        mqtt_cfg = config.section("smarthome").get("mqtt") or {}
        if mqtt_cfg.get("enabled") and mqtt_cfg.get("host"):
            try:
                self.mqtt = MQTTBridge(
                    str(mqtt_cfg["host"]),
                    int(mqtt_cfg.get("port") or 1883),
                    username=config.mqtt_username,
                    password=config.mqtt_password,
                    topic_prefix=str(mqtt_cfg.get("topic_prefix") or "grok-spot"),
                )
                self.mqtt.connect()
            except Exception as exc:  # noqa: BLE001
                logger.warning("MQTT not started: %s", exc)
                self.mqtt = None
        self.smarthome = SmartHomeController(
            ha,
            self.mqtt,
            matter_via_ha=True,
            enabled=config.smarthome_enabled,
        )
        tools_cfg = config.section("tools")
        self.tools = ToolRegistry(
            self.memory,
            self.tasks,
            ha,
            smarthome=self.smarthome,
            enable_web_search=bool(tools_cfg.get("web_search", True)),
            enable_x_search=bool(tools_cfg.get("x_search", False)),
        )
        offline_cfg = config.section("offline")
        mesh_cfg = config.section("mesh")
        self.offline = OfflineManager(
            ConnectivityMonitor(
                host=str(offline_cfg.get("check_host") or "api.grok.com"),
                timeout=float(offline_cfg.get("check_timeout_seconds") or 3),
            ),
            build_mesh_provider(mesh_cfg),
            OfflineTTS(str(offline_cfg.get("tts_backend") or "auto"), voice=offline_cfg.get("tts_voice")),
            auto_failover=bool(offline_cfg.get("auto_failover", True)),
        )
        usage_cfg = config.section("usage")
        self.usage = UsageTracker(
            config.db_path.with_name("usage.json"),
            allowance_minutes=float(usage_cfg.get("allowance_minutes") or 300),
            reset_day=int(usage_cfg.get("reset_day") or 1),
        )
        companion_cfg = config.section("companion")
        self.companion = CompanionHub(hostname=config.hostname)
        self.companion_server: CompanionServer | None = None
        self._companion_cfg = companion_cfg
        fw_cfg = dict(config.section("firewall"))
        if config.ha_url and not fw_cfg.get("home_assistant_host"):
            from urllib.parse import urlparse as _urlparse

            host = _urlparse(config.ha_url).hostname
            if host:
                fw_cfg["home_assistant_host"] = host
        self.firewall = FirewallEngine(FirewallPolicy.from_config(fw_cfg))
        self.pqe = build_pqe_provider(config.section("pqe"))
        inter_cfg = config.section("intercom")
        self.intercom = IntercomMesh(
            hostname=config.hostname,
            http_port=int(companion_cfg.get("port") or 8742),
            group=str(inter_cfg.get("group") or "239.255.87.42"),
            port=int(inter_cfg.get("port") or 8744),
            enabled=bool(inter_cfg.get("enabled", True)),
            pqe=self.pqe,
        )
        wy_cfg = config.section("wyoming")
        wake_cfg = config.section("wake")
        phrases = list(wake_cfg.get("phrases") or ["Hey Grok", "Hey NOIC"])
        self.wyoming = WyomingSatellite(
            name=config.hostname,
            host=str(wy_cfg.get("bind") or "0.0.0.0"),
            port=int(wy_cfg.get("port") or 10700),
            phrases=phrases,
            on_detect=lambda _name: self.wake.trigger(),
            enabled=bool(wy_cfg.get("enabled", False)),
        )
        audio_cfg = config.section("audio")
        self.audio_config = AudioConfig(
            sample_rate=config.sample_rate,
            channels=int(audio_cfg.get("channels") or 1),
            block_ms=int(audio_cfg.get("block_ms") or 40),
            input_device=audio_cfg.get("input_device"),
            output_device=audio_cfg.get("output_device"),
            mute_mic_while_speaking=bool(audio_cfg.get("mute_mic_while_speaking", True)),
            duck_while_speaking=bool(audio_cfg.get("duck_while_speaking", True)),
            duck_gain=float(audio_cfg.get("duck_gain") or 0.15),
        )
        self.audio: AudioIO = NullAudioIO(self.audio_config) if use_null_audio else AudioIO(self.audio_config)
        hw = config.section("hardware")
        self.hardware = build_hardware(bool(hw.get("echo_spot")), str(hw.get("mute_sysfs")))
        wake_cfg = config.section("wake")
        resolved_wake = resolve_wake_models(
            phrases=list(wake_cfg.get("phrases") or ["Hey Grok", "Hey NOIC"]),
            custom_models=dict(wake_cfg.get("custom_models") or {}),
            openwakeword_models=list((wake_cfg.get("openwakeword") or {}).get("models") or ["hey_jarvis"]),
        )
        oww = dict(wake_cfg.get("openwakeword") or {})
        if resolved_wake["models"]:
            oww["models"] = resolved_wake["models"]
        self.wake = build_wake_detector(
            config.wake_mode,
            ptt=config.ptt,
            keys=list(wake_cfg.get("ptt_keys") or ["space", "enter"]),
            openwakeword_cfg=oww,
        )
        self.ui = self._build_ui()
        self._always_on_cooldown = 1.0
        self.scheduler = TaskScheduler(
            self.tasks,
            on_timer=self._on_timer_fired,
            on_reminder=self._on_reminder_fired,
        )
        self._stop = asyncio.Event()
        self._session_transcripts: list[str] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self._audio_queue: asyncio.Queue[bytes] | None = None
        self.companion.on_complete = self._on_companion_complete

    @property
    def persona_name(self) -> str:
        return self.persona.name

    @persona_name.setter
    def persona_name(self, value: str) -> None:
        self.apply_persona(value)

    def apply_persona(self, name: str) -> None:
        self.persona = load_persona(name)
        self._set_ui(persona=self.persona.name)
        self.companion.update_status(persona=self.persona.name)

    def apply_voice(self, name: str) -> None:
        self.voice = normalize_voice(name)
        self.companion.update_status(voice=self.voice)

    def apply_language(self, language: str) -> None:
        self.language = language
        self.companion.update_status(language=language)

    def set_force_offline(self, value: bool) -> None:
        self.offline.force_offline = bool(value)
        self.companion.update_status(offline=bool(value), mesh_mode=self.offline.decide().mode != "online")

    def _on_companion_complete(self, step: CompanionStep) -> None:
        self._play_chime()
        self._set_ui(mode="wink", caption=step.title or "Done", status="wink")

    def _build_ui(self):
        if not self.config.ui_enabled:
            return HeadlessUI()
        try:
            import pygame  # noqa: F401
        except ImportError:
            logger.warning("pygame is not installed; falling back to headless UI")
            return HeadlessUI()
        ui_cfg = self.config.section("ui")
        return RoundUI(
            size=int(ui_cfg.get("size") or 480),
            fps=int(ui_cfg.get("fps") or 30),
            circular=bool(ui_cfg.get("circular", True)),
            show_captions=bool(ui_cfg.get("show_captions", True)),
            on_key=self._on_ui_key,
            persona=self.persona.name,
        )

    def _on_ui_key(self, name: str) -> None:
        if isinstance(self.wake, KeyboardWakeDetector):
            self.wake.notify_key(name)
        elif name.lower() in {"space", "return", "enter"}:
            self.wake.trigger()

    def _set_ui(self, **kwargs: Any) -> None:
        active = self.tasks.list_timers()
        if active:
            soonest = active[0]
            label = soonest.get("label") or "Timer"
            kwargs.setdefault("timer_label", f"{label}")
        else:
            kwargs.setdefault("timer_label", None)
        kwargs.setdefault("persona", self.persona.name)
        if kwargs.get("mode") and kwargs.get("mode") != "alert":
            kwargs.setdefault("alert", False)
        self.ui.update(**kwargs)

    def _on_timer_fired(self, timer: dict[str, Any]) -> None:
        label = timer.get("label") or "Timer"
        logger.info("timer fired: %s", label)
        self._play_chime()
        self._set_ui(mode="alert", alert=True, status=f"{label} done", caption=f"{label} finished")

    def _on_reminder_fired(self, reminder: dict[str, Any]) -> None:
        text = reminder.get("text") or "Reminder"
        logger.info("reminder due: %s", text)
        self._play_chime()
        self._set_ui(mode="alert", alert=True, status="Reminder", caption=text)

    def _play_chime(self) -> None:
        samples = synthesize_chime(self.config.sample_rate)
        self.audio.play(samples.tobytes())

    def build_instructions(self) -> str:
        memory_cfg = self.config.section("memory")
        summary = self.memory.prompt_summary(
            max_people=int(memory_cfg.get("max_people_in_prompt") or 12),
            max_facts=int(memory_cfg.get("max_facts_in_prompt") or 16),
            max_notes=int(memory_cfg.get("max_notes_in_prompt") or 4),
        )
        extras = []
        timers = self.tasks.list_timers()
        if timers:
            extras.append("Active timers: " + ", ".join(
                f"{t.get('label') or 'timer'}#{t['id']}" for t in timers
            ))
        if self.language and self.language != "English":
            extras.append(f"Always reply in {self.language}.")
        if not self.smarthome.enabled:
            extras.append("Smart home control is turned off in Settings.")
        return build_system_prompt(
            self.persona,
            summary,
            custom_instructions=self.config.custom_instructions,
            extra_context="\n".join(extras) if extras else None,
            tool_names=self.tools.names,
        )

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._audio_queue = asyncio.Queue(maxsize=64)
        logging.basicConfig(
            level=getattr(logging, str(self.config.section("logging").get("level") or "INFO").upper(), logging.INFO),
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        logger.info("grok-spot starting (wake=%s, persona=%s, voice=%s)", self.config.wake_mode, self.persona.name, self.voice)
        self._start_companion()
        try:
            self.intercom.start()
        except Exception as exc:  # noqa: BLE001
            logger.warning("intercom not started: %s", exc)
        try:
            self.wyoming.start()
        except Exception as exc:  # noqa: BLE001
            logger.warning("wyoming satellite not started: %s", exc)
        self.ui.start()
        if getattr(self.ui, "error", None):
            logger.warning("%s; continuing headless", self.ui.error)
            self.ui = HeadlessUI()
        self.wake.start()
        self.scheduler.start()
        try:
            self.audio.start()
        except Exception as exc:  # noqa: BLE001
            logger.warning("audio device unavailable (%s); continuing with silent I/O", exc)
            self.audio = NullAudioIO(self.audio_config)
            self.audio.start()

        self._set_ui(mode="idle", status="idle", caption="")
        try:
            while not self._stop.is_set():
                await self._idle_until_wake()
                if self._stop.is_set():
                    break
                await self._run_session()
                self._set_ui(mode="idle", status="idle", caption="")
                if self.config.wake_mode == "always_on":
                    await asyncio.sleep(self._always_on_cooldown)
        finally:
            await self.shutdown()

    async def _idle_until_wake(self) -> None:
        logger.info("idle — waiting for wake (%s)", self.wake.name)
        self._set_ui(mode="idle", status="waiting")
        while not self._stop.is_set():
            muted = self.hardware.is_muted()
            self.audio.set_hardware_muted(muted)
            ui_mode = "idle"
            caption = ""
            if self.companion.snapshot().get("wink"):
                ui_mode = "wink"
                caption = self.companion.caption
            elif self.companion.snapshot().get("companion", {}).get("busy"):
                ui_mode = "companion"
                caption = self.companion.caption
            self.firewall.offline_mesh = self.offline.decide().mode != "online"
            badge = self.firewall.status().badge
            self._set_ui(muted=muted, mode=ui_mode, caption=caption, extra={"privacy_badge": badge})
            net = lan_status()
            self.companion.update_status(
                muted=muted,
                voice=self.voice,
                persona=self.persona.name,
                wifi=net.wifi,
            )
            chunk = await asyncio.to_thread(self.audio.read, 0.05)
            if chunk:
                self.wake.feed_audio(chunk, self.config.sample_rate)
            if self.hardware.poll_wake():
                self.wake.trigger()
            if await asyncio.to_thread(self.wake.wait, 0.05):
                if muted:
                    logger.info("wake ignored while muted")
                    continue
                return
            await asyncio.sleep(0)

    def _start_companion(self) -> None:
        cfg = self._companion_cfg
        if not cfg.get("enabled", True):
            return
        try:
            server = CompanionServer(
                self.companion,
                host=str(cfg.get("bind") or "0.0.0.0"),
                port=int(cfg.get("port") or 8742),
                extra=self._companion_extra,
                mdns=bool(cfg.get("mdns", True)),
                webui=self._webui_context() if cfg.get("webui", True) else None,
            )
            server.start()
            self.companion_server = server
            self.intercom.http_port = server.port
        except Exception as exc:  # noqa: BLE001
            logger.warning("companion server not started: %s", exc)

    def _privacy_badge(self) -> str | None:
        self.firewall.offline_mesh = self.offline.decide().mode != "online" or bool(self.offline.force_offline)
        return privacy_badge_label(
            amazon_blocked=self.firewall.policy.amazon_would_be_blocked(),
            offline_mesh=self.firewall.offline_mesh,
        )

    def _companion_extra(self) -> dict[str, Any]:
        fw = self.firewall.status()
        net = lan_status()
        return {
            "usage": self.usage.snapshot().as_dict(),
            "offline": self.offline.status(),
            "smarthome": self.smarthome.summary(),
            "firewall": fw.as_dict(),
            "privacy_badge": fw.badge,
            "privacy_subtitle": privacy_badge_subtitle(fw.badge),
            "intercom": self.intercom.status(),
            "wyoming": self.wyoming.status(),
            "pqe": provider_status(self.pqe),
            "memory_preview": viewer_lines(self.memory),
            "wifi": net.wifi,
            "network": net.as_dict(),
        }

    def _webui_context(self) -> WebUIContext:
        return WebUIContext(
            extra=self._companion_extra,
            on_settings=self.apply_web_settings,
            get_memory=self.memory.export_markdown,
            put_memory=lambda text, replace: self.memory.import_markdown(text, replace=replace),
            export_bundle=self.export_settings_bundle,
            import_bundle=self.import_settings_bundle,
            get_firewall=lambda: self.firewall.status().as_dict(),
            get_intercom=self.intercom.status,
            drop_in=lambda payload: self.intercom.handle_invite(payload).as_dict()
            if payload.get("invite_id") or payload.get("status")
            else self.intercom.invite(payload.get("to_id")).as_dict(),
        )

    def apply_web_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Apply phone-UI settings, persist to YAML, and update live daemon state."""
        if "persona" in patch and patch["persona"]:
            self.apply_persona(str(patch["persona"]))
        if "voice" in patch and patch["voice"]:
            self.apply_voice(str(patch["voice"]))
        if "language" in patch and patch["language"]:
            self.apply_language(str(patch["language"]))
        if "muted" in patch:
            muted = bool(patch["muted"])
            self.audio.set_hardware_muted(muted)
            self.companion.update_status(muted=muted)
            self._set_ui(muted=muted)
        if "volume_pct" in patch:
            self.companion.update_status(volume_pct=int(patch["volume_pct"]))
        if "smarthome_enabled" in patch:
            self.smarthome.enabled = bool(patch["smarthome_enabled"])
        if "mesh_enabled" in patch:
            self.set_force_offline(bool(patch["mesh_enabled"]))
        if "firewall_enabled" in patch:
            self.firewall.policy.enabled = bool(patch["firewall_enabled"])
        if "intercom_enabled" in patch:
            self.intercom.enabled = bool(patch["intercom_enabled"])
        path = self.config.config_path
        if path:
            persist_settings(
                path,
                voice=self.voice.capitalize() if self.voice else None,
                persona=self.persona.name,
                language=self.language,
                smarthome_enabled=self.smarthome.enabled,
                mesh_enabled=bool(self.offline.force_offline),
                auto_failover=self.offline.auto_failover,
                companion_enabled=bool(self._companion_cfg.get("enabled", True)),
                firewall_enabled=self.firewall.policy.enabled,
                intercom_enabled=self.intercom.enabled,
            )
        return {"ok": True, **self.companion.snapshot(), **self._companion_extra()}

    def export_settings_bundle(self) -> dict[str, Any]:
        raw = dict(self.config.raw)
        return export_bundle(raw, memory_markdown=self.memory.export_markdown())

    def import_settings_bundle(self, bundle: dict[str, Any]) -> dict[str, Any]:
        merged = import_bundle(self.config.raw, bundle)
        self.config.raw.update(merged)
        markdown = str(bundle.get("memory_markdown") or "")
        if markdown.strip():
            self.memory.import_markdown(markdown, replace=False)
        path = self.config.config_path
        if path:
            persist_settings(
                path,
                voice=str((merged.get("voice") or {}).get("name") or self.voice),
                persona=str((merged.get("persona") or {}).get("preset") or self.persona.name),
                language=str((merged.get("spot") or {}).get("language") or self.language),
                smarthome_enabled=bool((merged.get("smarthome") or {}).get("enabled", self.smarthome.enabled)),
                mesh_enabled=bool((merged.get("mesh") or {}).get("enabled", False)),
                firewall_enabled=bool((merged.get("firewall") or {}).get("enabled", True)),
                intercom_enabled=bool((merged.get("intercom") or {}).get("enabled", True)),
            )
        persona = (merged.get("persona") or {}).get("preset")
        if persona:
            self.apply_persona(str(persona))
        voice = (merged.get("persona") or {}).get("voice") or (merged.get("voice") or {}).get("name")
        if voice:
            self.apply_voice(str(voice))
        return {"ok": True}

    async def _run_offline_session(self, decision_reason: str) -> None:
        logger.info("offline / mesh session (%s)", decision_reason)
        self._set_ui(mode="offline", status="offline", caption="Offline")
        self.companion.update_status(offline=True, mode="offline")
        reply = self.offline.handle_query_text("internet down")
        if reply.audio:
            self.audio.play(reply.audio)
        else:
            self._play_chime()
        self._set_ui(mode="offline", caption=(reply.text or "")[:80])
        await asyncio.sleep(2.0)

    async def _run_session(self) -> None:
        decision = self.offline.decide()
        if decision.mode != "online":
            await self._run_offline_session(decision.reason)
            return
        if not self.config.api_key:
            logger.error("XAI_API_KEY is not set; cannot open a realtime session")
            self._set_ui(mode="idle", caption="Set XAI_API_KEY")
            await asyncio.sleep(1.5)
            return
        self.usage.begin_session()

        self._session_transcripts = []
        last_activity = time.monotonic()
        idle_timeout = self.config.idle_timeout_seconds

        def on_audio(pcm: bytes) -> None:
            self.audio.set_speaking(True)
            self.audio.play(pcm)
            self._set_ui(mode="speaking", audio_level=rms_level(pcm), status="speaking")

        def on_interrupt() -> None:
            self.audio.clear_playback()
            self.audio.set_speaking(False)
            self._set_ui(mode="listening", status="listening")

        def on_state(state: SessionState) -> None:
            nonlocal last_activity
            last_activity = time.monotonic()
            if state.user_transcript:
                self._session_transcripts.append(state.user_transcript)
            mode = "listening" if state.listening else "thinking" if state.thinking else "speaking" if state.speaking else "listening"
            caption = state.user_transcript or state.assistant_transcript
            self.audio.set_speaking(state.speaking)
            self._set_ui(mode=mode, caption=caption[-80:] if caption else "", status=mode)

        client = RealtimeClient(
            url=self.config.realtime_url,
            api_key=self.config.api_key,
            instructions=self.build_instructions(),
            voice=normalize_voice(self.voice),
            tools=self.tools,
            sample_rate=self.config.sample_rate,
            reasoning_effort=self.config.section("api").get("reasoning_effort"),
            goodbye_phrases=self.config.goodbye_phrases,
            on_audio=on_audio,
            on_interrupt=on_interrupt,
            on_state=on_state,
        )
        logger.info("opening realtime session %s", self.config.realtime_url)
        self._set_ui(mode="listening", status="connecting")
        try:
            await client.connect()
        except Exception as exc:  # noqa: BLE001
            logger.error("failed to connect: %s", exc)
            if self.offline.auto_failover or self.offline.force_offline:
                await self._run_offline_session(str(exc))
                return
            self._set_ui(mode="idle", caption="Connection failed")
            await asyncio.sleep(1.5)
            return

        try:
            while not self._stop.is_set() and not client.state.closed:
                muted = self.hardware.is_muted()
                self.audio.set_hardware_muted(muted)
                chunk = await asyncio.to_thread(self.audio.read, 0.04)
                if chunk and not muted:
                    await client.send_audio(chunk)
                    if rms_level(chunk) > 0.04:
                        last_activity = time.monotonic()
                if client.state.speaking or client.state.listening or client.state.thinking:
                    last_activity = time.monotonic()
                if client.goodbye_requested:
                    logger.info("goodbye detected; closing session")
                    break
                if time.monotonic() - last_activity >= idle_timeout:
                    logger.info("idle timeout reached; closing session")
                    break
                if client.ws is None:
                    break
                await asyncio.sleep(0)
        finally:
            await client.close()
            self.audio.set_speaking(False)
            self.audio.clear_playback()
            self.usage.end_session()
            self._save_session_note()

    def _save_session_note(self) -> None:
        snippets = [text.strip() for text in self._session_transcripts if text and text.strip()]
        if not snippets:
            return
        unique: list[str] = []
        for item in snippets:
            if item not in unique:
                unique.append(item)
        summary = " / ".join(unique[-4:])
        if len(summary) > 240:
            summary = summary[:237] + "..."
        self.memory.add_conversation_note(summary)

    async def shutdown(self) -> None:
        self._stop.set()
        self.scheduler.stop()
        self.wake.stop()
        self.audio.stop()
        self.ui.stop()
        self.hardware.close()
        self.memory.close()
        self.tasks.close()
        if self.companion_server:
            self.companion_server.stop()
        self.intercom.stop()
        self.wyoming.stop()
        if self.mqtt:
            self.mqtt.close()
        logger.info("grok-spot stopped")

    def request_stop(self) -> None:
        self._stop.set()
        self.wake.trigger()
