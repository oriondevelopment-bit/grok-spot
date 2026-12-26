#!/usr/bin/env python3
import asyncio
import logging
import mmap
import os
import queue
import select
import signal
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ.setdefault("TZ", "MST7MDT,M3.2.0,M11.1.0")
if hasattr(time, "tzset"):
    time.tzset()

import numpy as np
import pygame
import yaml
from dotenv import load_dotenv
from grok_spot.audio import AudioIO, apply_gain, rms_level
from grok_spot.bot_face import draw_grok_bot, load_fonts
from grok_spot.config import load_config
from grok_spot.daemon import GrokSpotDaemon
from grok_spot.settings_ui import draw_companion_steps, draw_settings_page
from grok_spot.spot_settings import (
    SettingsState,
    apply_action,
    hit_test,
    persist_settings as persist_settings_yaml,
    settings_from_config,
    snapshot_persist,
)
from grok_spot.ui import UIState

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("grok_spot.spot")

CONFIG_PATH = Path("/data/grok-spot/config.yaml")
PERSONAS = ["snarky", "helpful", "jarvis", "concise", "pirate"]
VOICES = [
    ("Ara", "F"),
    ("Rex", "M"),
    ("Eve", "F"),
    ("Leo", "M"),
    ("Sal", "N"),
]
LANGUAGES = [
    "English",
    "Spanish",
    "French",
    "German",
    "Italian",
    "Portuguese",
    "Japanese",
]


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("1.1.1.1", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "offline"


def persist_settings(*, voice: str, persona: str, language: str, **extra) -> None:
    try:
        persist_settings_yaml(
            CONFIG_PATH,
            voice=voice,
            persona=persona,
            language=language,
            **{k: v for k, v in extra.items() if k in {
                "smarthome_enabled", "mesh_enabled", "auto_failover", "companion_enabled",
                "firewall_enabled", "intercom_enabled",
            }},
        )
        logger.info("Saved settings to %s (voice=%s persona=%s lang=%s)", CONFIG_PATH, voice, persona, language)
    except Exception as exc:
        logger.warning("Could not persist settings: %s", exc)


class SpotAudioIO(AudioIO):
    def __init__(self, config):
        super().__init__(config)
        self._in_proc = None
        self._dl1_proc = None
        self._out_proc = None
        self._in_thread = None
        self._out_thread = None
        self._in_rate = 16000
        self._api_rate = int(config.sample_rate or 24000)
        self._hw_out_rate = 48000

    def _spawn_aplay(self):
        return subprocess.Popen(
            [
                "aplay", "-q", "-D", "hw:0,23", "-f", "S16_LE",
                "-r", str(self._hw_out_rate), "-c", "2",
                "--period-size=768", "--buffer-size=3072", "-t", "raw",
            ],
            stdin=subprocess.PIPE,
            bufsize=0,
        )

    def start(self, on_input=None) -> None:
        self._on_input = on_input
        self._running = True

        self._dl1_proc = subprocess.Popen(
            ["arecord", "-q", "-D", "hw:0,1", "-f", "S16_LE", "-r", "48000", "-c", "2", "-t", "raw"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(0.15)
        self._in_proc = subprocess.Popen(
            [
                "arecord", "-q", "-D", "hw:0,22", "-f", "S24_3LE",
                "-r", str(self._in_rate), "-c", "6",
                "--period-size=512", "--buffer-size=2048", "-t", "raw",
            ],
            stdout=subprocess.PIPE,
            bufsize=0,
        )
        self._out_proc = self._spawn_aplay()

        self._in_thread = threading.Thread(target=self._capture_loop, name="spot-mic", daemon=True)
        self._out_thread = threading.Thread(target=self._playback_loop, name="spot-spk", daemon=True)
        self._in_thread.start()
        self._out_thread.start()
        logger.info("SpotAudioIO started (mic=hw:0,22 4-mic S24_3LE, spk=hw:0,23 48kHz stereo + DL1)")
        self.play_tone([(523.25, 0.07), (783.99, 0.10)], amp=0.14)

    def play_tone(self, notes, amp: float = 0.14) -> None:
        try:
            sr = self._api_rate
            parts = []
            for freq, dur in notes:
                t = np.linspace(0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
                env = np.minimum(1.0, t / 0.01) * np.minimum(1.0, (dur - t) / 0.02)
                wave = (amp * env * np.sin(2.0 * np.pi * freq * t) * 32767.0).astype(np.int16)
                parts.append(wave.tobytes())
            self.play(b"".join(parts))
        except Exception:
            pass

    def _capture_loop(self) -> None:
        frame_bytes = 6 * 3
        chunk_frames = 640
        chunk_bytes = chunk_frames * frame_bytes
        n_out = int(round(chunk_frames * self._api_rate / self._in_rate))
        xp = np.linspace(0.0, 1.0, chunk_frames, endpoint=False)
        x = np.linspace(0.0, 1.0, n_out, endpoint=False)

        stdout = self._in_proc.stdout
        buf = bytearray()
        frames_read = 0
        while self._running and stdout is not None:
            data = stdout.read(chunk_bytes - len(buf))
            if not data:
                break
            buf.extend(data)
            if len(buf) < chunk_bytes:
                continue
            raw = np.frombuffer(buf[:chunk_bytes], dtype=np.uint8)
            del buf[:chunk_bytes]
            frames_read += 1

            b = raw.reshape(chunk_frames, 6, 3).astype(np.int32)
            s24 = b[:, :4, 0] | (b[:, :4, 1] << 8) | (b[:, :4, 2] << 16)
            s24 = np.where(s24 >= 0x800000, s24 - 0x1000000, s24)
            mono = np.mean(s24, axis=1) / 16.0
            if self._in_rate != self._api_rate:
                mono = np.interp(x, xp, mono)
            captured = np.clip(mono, -32768, 32767).astype(np.int16).tobytes()

            with self._lock:
                speaking = self._speaking
                muted = self._hardware_muted
                duck = self.config.duck_while_speaking
                mute_mic = self.config.mute_mic_while_speaking
                duck_gain = self.config.duck_gain
            processed = captured
            if muted or (speaking and mute_mic):
                processed = b"\x00" * len(captured)
            elif speaking and duck:
                processed = apply_gain(captured, duck_gain)
            self.last_input_level = rms_level(processed)
            if frames_read == 1:
                logger.info("SpotAudioIO mic stream active (first frame rms=%.4f)", self.last_input_level)
            try:
                self._input_queue.put_nowait(processed)
            except queue.Full:
                try:
                    self._input_queue.get_nowait()
                    self._input_queue.put_nowait(processed)
                except queue.Empty:
                    pass
            if self._on_input is not None:
                try:
                    self._on_input(processed)
                except Exception:
                    pass

    def _playback_loop(self) -> None:
        while self._running:
            try:
                chunk = self._output_queue.get(timeout=0.04)
            except queue.Empty:
                self.last_output_level = 0.0
                continue
            self.last_output_level = rms_level(chunk)
            samples = np.frombuffer(chunk, dtype=np.int16)
            if samples.size == 0:
                continue
            if self._api_rate == 24000 and self._hw_out_rate == 48000:
                s = samples.astype(np.float32)
                up = np.empty(s.size * 2, dtype=np.float32)
                up[0::2] = s
                up[1:-1:2] = 0.5 * (s[:-1] + s[1:])
                up[-1] = s[-1]
                s16 = np.clip(up, -32768, 32767).astype(np.int16)
            else:
                s16 = samples
            stereo = np.column_stack((s16, s16)).reshape(-1).tobytes()
            if self._out_proc is None or self._out_proc.poll() is not None:
                logger.warning("SpotAudioIO respawning aplay")
                self._out_proc = self._spawn_aplay()
            try:
                self._out_proc.stdin.write(stereo)
            except Exception as exc:
                logger.warning("SpotAudioIO aplay write error: %s", exc)
                try:
                    self._out_proc.terminate()
                except Exception:
                    pass
                self._out_proc = None

    def stop(self) -> None:
        self._running = False
        for p in (self._in_proc, self._out_proc, self._dl1_proc):
            if p is not None:
                try:
                    p.terminate()
                except Exception:
                    pass
        self._in_proc = None
        self._out_proc = None
        self._dl1_proc = None


class SpotControls:
    EV_KEY = 1
    EV_ABS = 3
    KEY_VOLUMEDOWN = 114
    KEY_VOLUMEUP = 115
    KEY_POWER = 116
    BTN_TOUCH = 330
    ABS_X = 0
    ABS_Y = 1
    ABS_MT_POS_X = 0x35
    ABS_MT_POS_Y = 0x36
    ABS_MT_TRACKING_ID = 0x39
    EVENT_FMT = "<qqHHi"
    EVENT_SIZE = struct.calcsize(EVENT_FMT)

    def __init__(self, daemon: GrokSpotDaemon, audio: SpotAudioIO, ui, loop, language: str = "English"):
        self.daemon = daemon
        self.audio = audio
        self.ui = ui
        self.loop = loop
        self.settings = SettingsState(
            language=language,
            persona=str(getattr(daemon, "persona_name", "snarky")),
            voice=str(getattr(daemon, "voice", "Ara")).capitalize(),
            wifi_label=get_local_ip(),
            smarthome_enabled=bool(getattr(daemon.smarthome, "enabled", True)),
            mesh_enabled=bool(daemon.offline.mesh.available() or daemon.config.section("mesh").get("enabled")),
            auto_failover=bool(daemon.offline.auto_failover),
            companion_enabled=True,
        )
        self.settings_open = False
        self.settings_last_touch = 0.0
        self.ip_addr = self.settings.wifi_label
        self._dirty_session = False
        self._active_client = None
        self._stop = threading.Event()
        self._thread = None

    @property
    def language(self) -> str:
        return self.settings.language

    @language.setter
    def language(self, value: str) -> None:
        self.settings.language = value

    @property
    def pcm(self) -> int:
        return self.settings.pcm

    @pcm.setter
    def pcm(self, value: int) -> None:
        self.settings.pcm = value

    @property
    def muted(self) -> bool:
        return self.settings.muted

    @muted.setter
    def muted(self, value: bool) -> None:
        self.settings.muted = value

    @property
    def volume_pct(self) -> int:
        return self.settings.volume_pct

    @property
    def voice_label(self) -> str:
        cur = str(getattr(self.daemon, "voice", "Ara")).capitalize()
        for name, tag in VOICES:
            if name.lower() == cur.lower():
                return f"{name} ({tag})"
        return cur

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="spot-controls", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _apply_session_change(self) -> None:
        persist_settings(**snapshot_persist(self.settings))
        self._dirty_session = True
        self.settings.dirty = True

    def flush_session_if_dirty(self) -> None:
        if not self._dirty_session:
            return
        self._dirty_session = False
        client = self._active_client
        if client is not None:
            logger.info("Reconnecting Realtime session to apply new voice/persona/language")
            client.goodbye_requested = True
            self.ui.update(caption=f"Applying {self.voice_label}...")

    def set_volume(self, new_pcm: int) -> None:
        self.settings.pcm = max(55, min(155, new_pcm))
        pct = self.volume_pct
        subprocess.run(
            ["amixer", "-q", "-c", "0", "sset", "PCM", str(self.pcm)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.ui.update(caption=f"Volume {pct}%")
        self.audio.play_tone([(660.0 if pct > 0 else 330.0, 0.04)], amp=0.14)
        logger.info("Volume -> PCM=%d (%d%%)", self.pcm, pct)

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        self.audio.set_hardware_muted(self.muted)
        self.ui.update(muted=self.muted, caption="Muted" if self.muted else "Mic live")
        self.audio.play_tone([(330.0, 0.05)] if self.muted else [(587.33, 0.05)], amp=0.14)
        logger.info("Mute -> %s", self.muted)

    def cycle_persona(self) -> None:
        caption = apply_action(self.settings, "persona")
        self.daemon.apply_persona(self.settings.persona)
        self.ui.update(persona=self.settings.persona, caption=caption or "")
        self.audio.play_tone([(698.46, 0.05)], amp=0.14)
        logger.info("Persona -> %s", self.settings.persona)
        self._apply_session_change()

    def cycle_voice(self) -> None:
        caption = apply_action(self.settings, "voice")
        self.daemon.apply_voice(self.settings.voice)
        self.ui.update(caption=caption or f"Voice: {self.voice_label}")
        self.audio.play_tone([(783.99, 0.05)], amp=0.14)
        logger.info("Voice -> %s", self.settings.voice)
        self._apply_session_change()

    def cycle_language(self) -> None:
        caption = apply_action(self.settings, "language")
        self.daemon.apply_language(self.settings.language)
        self.ui.update(caption=caption or "")
        self.audio.play_tone([(659.25, 0.05)], amp=0.14)
        logger.info("Language -> %s", self.settings.language)
        self._apply_session_change()

    def handle_tap(self, x: int, y: int) -> None:
        now = time.monotonic()
        if not self.settings_open:
            self.settings_open = True
            self.settings.page = "main"
            self.settings_last_touch = now
            self.ip_addr = get_local_ip()
            self.settings.wifi_label = self.ip_addr
            self.audio.play_tone([(523.25, 0.035)], amp=0.10)
            logger.info("Touch (%d,%d) -> open settings", x, y)
            return

        self.settings_last_touch = now
        action = hit_test(self.settings.page, x, y)
        if self.settings.page == "main":
            # Live-device hitboxes: volume / mute / persona / voice / language / back.
            if action == "vol_down":
                self.set_volume(self.pcm - 8)
            elif action == "vol_up":
                self.set_volume(self.pcm + 8)
            elif action == "mute":
                self.toggle_mute()
            elif action == "persona":
                self.cycle_persona()
            elif action == "voice":
                self.cycle_voice()
            elif action == "language":
                self.cycle_language()
            elif action == "more":
                self.settings.page = "more"
                self.audio.play_tone([(523.25, 0.035)], amp=0.10)
            elif action == "back":
                self.settings_open = False
                self.settings.page = "main"
                self.audio.play_tone([(392.0, 0.035)], amp=0.10)
                self.flush_session_if_dirty()
                logger.info("Touch (%d,%d) -> close settings", x, y)
            return

        caption = apply_action(self.settings, action)
        if self.settings.page == "main" and action in {"back", "main"}:
            self.audio.play_tone([(392.0, 0.035)], amp=0.10)
            return
        if action in {"ha", "mesh", "companion", "voice_f", "voice_m", "voice_n", "toggle"}:
            if action.startswith("voice_"):
                self.daemon.apply_voice(self.settings.voice)
            if action == "ha":
                self.daemon.smarthome.enabled = self.settings.smarthome_enabled
            if action == "mesh":
                self.daemon.set_force_offline(self.settings.mesh_enabled)
            if action == "toggle":
                self.daemon.firewall.policy.enabled = self.settings.firewall_enabled
            self._apply_session_change()
            self.ui.update(caption=caption or "")
            self.audio.play_tone([(698.46, 0.05)], amp=0.14)
        elif caption:
            self.ui.update(caption=caption)

    def _run(self) -> None:
        fds = {}
        for path in ("/dev/input/event0", "/dev/input/event4", "/dev/input/event5"):
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                fds[fd] = path
                logger.info("SpotControls listening on %s (event_size=%d)", path, self.EVENT_SIZE)
            except Exception as exc:
                logger.warning("SpotControls could not open %s: %s", path, exc)
        if not fds:
            return

        tx, ty = 240, 240
        touch_down = False
        last_tap_t = 0.0
        try:
            while not self._stop.is_set():
                if self.settings_open and (time.monotonic() - self.settings_last_touch > 20.0):
                    self.settings_open = False
                    self.settings.page = "main"
                    self.flush_session_if_dirty()
                rlist, _, _ = select.select(list(fds.keys()), [], [], 0.2)
                for fd in rlist:
                    path = fds[fd]
                    try:
                        data = os.read(fd, self.EVENT_SIZE * 32)
                    except BlockingIOError:
                        continue
                    for off in range(0, len(data) - self.EVENT_SIZE + 1, self.EVENT_SIZE):
                        _, _, ev_type, code, val = struct.unpack_from(self.EVENT_FMT, data, off)
                        if path.endswith("event5"):
                            if ev_type == self.EV_ABS:
                                if code in (self.ABS_X, self.ABS_MT_POS_X):
                                    tx = max(0, min(479, val))
                                elif code in (self.ABS_Y, self.ABS_MT_POS_Y):
                                    ty = max(0, min(479, val))
                                elif code == self.ABS_MT_TRACKING_ID:
                                    if val >= 0:
                                        touch_down = True
                                    elif touch_down:
                                        touch_down = False
                                        now = time.monotonic()
                                        if now - last_tap_t > 0.22:
                                            last_tap_t = now
                                            self.handle_tap(tx, ty)
                            elif ev_type == self.EV_KEY and code == self.BTN_TOUCH:
                                if val == 1:
                                    touch_down = True
                                elif val == 0 and touch_down:
                                    touch_down = False
                                    now = time.monotonic()
                                    if now - last_tap_t > 0.22:
                                        last_tap_t = now
                                        self.handle_tap(tx, ty)
                        else:
                            if ev_type != self.EV_KEY:
                                continue
                            if code == self.KEY_VOLUMEUP and val in (1, 2):
                                self.set_volume(self.pcm + 6)
                            elif code == self.KEY_VOLUMEDOWN and val in (1, 2):
                                self.set_volume(self.pcm - 6)
                            elif code == self.KEY_POWER and val == 1:
                                self.toggle_mute()
        finally:
            for fd in fds:
                try:
                    os.close(fd)
                except Exception:
                    pass


class FramebufferUI:
    def __init__(self, *, size: int = 480, fps: int = 15, persona: str = "snarky"):
        self.size = size
        self.fps = fps
        self.state = UIState(persona=persona)
        self.controls = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def update(self, **kwargs) -> None:
        with self._lock:
            extra = kwargs.pop("extra", None)
            for k, v in kwargs.items():
                if hasattr(self.state, k):
                    setattr(self.state, k, v)
            if isinstance(extra, dict):
                self.state.extra.update(extra)

    def snapshot(self) -> UIState:
        with self._lock:
            return UIState(
                mode=self.state.mode,
                caption=self.state.caption,
                audio_level=self.state.audio_level,
                muted=self.state.muted,
                timer_label=self.state.timer_label,
                status=self.state.status,
                persona=self.state.persona,
                alert=self.state.alert,
                extra=dict(self.state.extra),
            )

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="fb-ui", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _draw_settings(self, surf, fonts_ui) -> None:
        ctrl = self.controls
        if ctrl is None:
            return
        usage = None
        try:
            usage = ctrl.daemon.usage.snapshot()
        except Exception:
            usage = None
        ctrl.settings.wifi_label = ctrl.ip_addr
        ctrl.settings.dirty = ctrl._dirty_session or ctrl.settings.dirty
        try:
            from grok_spot.memory_md import viewer_lines

            ctrl.settings.memory_lines = viewer_lines(ctrl.daemon.memory)
            ctrl.settings.privacy_badge = ctrl.daemon._privacy_badge()
        except Exception:
            pass
        draw_settings_page(pygame, surf, fonts_ui, ctrl.settings, usage=usage)

    def _run(self) -> None:
        try:
            with open("/sys/class/graphics/fb0/pan", "w") as f:
                f.write("0,0\n")
        except Exception:
            pass
        pygame.init()
        pygame.font.init()
        fonts = load_fonts(pygame, self.size)
        fonts_ui = (
            pygame.font.SysFont("dejavusans", 25, bold=True),
            pygame.font.SysFont("dejavusans", 19, bold=True),
            pygame.font.SysFont("dejavusans", 14),
        )
        surf = pygame.Surface((self.size, self.size), pygame.SRCALPHA)
        fb = open("/dev/fb0", "r+b")
        mm = mmap.mmap(fb.fileno(), self.size * self.size * 4)
        t0 = time.monotonic()
        frame_dt = 1.0 / self.fps
        try:
            while not self._stop.is_set():
                t_start = time.monotonic()
                if self.controls is not None and self.controls.settings_open:
                    self._draw_settings(surf, fonts_ui)
                else:
                    st = self.snapshot()
                    draw_grok_bot(
                        pygame,
                        surf,
                        st,
                        t_start - t0,
                        size=self.size,
                        show_captions=True,
                        show_clock=True,
                        fonts=fonts,
                        circular=True,
                        transparent=False,
                    )
                    try:
                        steps = self.controls.daemon.companion.snapshot().get("companion", {}).get("steps") if self.controls else None
                        if steps:
                            draw_companion_steps(pygame, surf, fonts_ui, steps)
                    except Exception:
                        pass
                raw = pygame.image.tobytes(surf, "BGRA")
                mm.seek(0)
                mm.write(raw)
                dt = time.monotonic() - t_start
                if dt < frame_dt:
                    time.sleep(frame_dt - dt)
        except Exception as exc:
            logger.exception("framebuffer loop error: %s", exc)
        finally:
            mm.close()
            fb.close()


async def main() -> None:
    load_dotenv("/data/grok-spot/.env", override=True)
    cfg = load_config(CONFIG_PATH)
    raw_cfg = yaml.safe_load(CONFIG_PATH.read_text()) or {}
    saved_lang = str((raw_cfg.get("spot") or {}).get("language") or "English")

    daemon = GrokSpotDaemon(cfg, use_null_audio=True)
    audio = SpotAudioIO(daemon.audio_config)
    ui = FramebufferUI(size=480, fps=15, persona=cfg.persona_name)
    loop = asyncio.get_running_loop()
    controls = SpotControls(daemon, audio, ui, loop, language=saved_lang)
    loaded = settings_from_config(raw_cfg, wifi_label=get_local_ip())
    controls.settings.smarthome_enabled = loaded.smarthome_enabled
    controls.settings.mesh_enabled = loaded.mesh_enabled
    controls.settings.auto_failover = loaded.auto_failover
    controls.settings.companion_enabled = loaded.companion_enabled
    controls.settings.firewall_enabled = loaded.firewall_enabled
    controls.settings.intercom_enabled = loaded.intercom_enabled
    daemon.firewall.policy.enabled = loaded.firewall_enabled
    daemon.intercom.enabled = loaded.intercom_enabled
    daemon.smarthome.enabled = loaded.smarthome_enabled
    daemon.offline.auto_failover = loaded.auto_failover
    ui.controls = controls
    daemon.audio = audio
    daemon.ui = ui
    daemon.hardware.is_muted = lambda: controls.muted

    # Inject language preference into session instructions
    orig_build = daemon.build_instructions
    def build_instructions_with_lang() -> str:
        base = orig_build()
        if controls.language and controls.language != "English":
            return f"{base}\n\nAlways reply in {controls.language}."
        return base
    daemon.build_instructions = build_instructions_with_lang

    # Capture active RealtimeClient so Settings -> APPLY & BACK reconnects immediately
    import grok_spot.daemon as daemon_mod
    orig_rt_cls = daemon_mod.RealtimeClient
    class TrackedRealtimeClient(orig_rt_cls):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            controls._active_client = self
    daemon_mod.RealtimeClient = TrackedRealtimeClient

    controls.start()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, daemon.request_stop)
        except NotImplementedError:
            pass
    try:
        await daemon.run()
    finally:
        controls.stop()


if __name__ == "__main__":
    asyncio.run(main())
