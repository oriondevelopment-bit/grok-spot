"""Pluggable wake-word / push-to-talk detectors."""

from __future__ import annotations

import logging
import sys
import threading
import time
from typing import Callable, Protocol

import numpy as np

logger = logging.getLogger("grok_spot.wake")


class WakeDetector(Protocol):
    name: str

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def wait(self, timeout: float | None = None) -> bool: ...
    def feed_audio(self, pcm16: bytes, sample_rate: int) -> None: ...
    def trigger(self) -> None: ...


class BaseWakeDetector:
    name = "base"

    def __init__(self) -> None:
        self._event = threading.Event()
        self._running = False

    def start(self) -> None:
        self._running = True

    def stop(self) -> None:
        self._running = False
        self._event.set()

    def trigger(self) -> None:
        self._event.set()

    def wait(self, timeout: float | None = None) -> bool:
        fired = self._event.wait(timeout)
        if fired:
            self._event.clear()
        return fired

    def feed_audio(self, pcm16: bytes, sample_rate: int) -> None:
        return None


class AlwaysOnWakeDetector(BaseWakeDetector):
    name = "always_on"

    def wait(self, timeout: float | None = None) -> bool:
        return self._running


class KeyboardWakeDetector(BaseWakeDetector):
    """Push-to-talk via Space / Enter, or any key in --ptt mode."""

    name = "keyboard"

    def __init__(self, keys: list[str] | None = None, ptt: bool = False):
        super().__init__()
        self.keys = {k.lower() for k in (keys or ["space", "enter"])}
        self.ptt = ptt
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        super().start()
        self._thread = threading.Thread(target=self._read_loop, name="grok-spot-ptt", daemon=True)
        self._thread.start()

    def notify_key(self, key_name: str) -> None:
        name = key_name.lower()
        if self.ptt or name in self.keys or name in {"return", "enter", "space"}:
            self.trigger()

    def _read_loop(self) -> None:
        if sys.platform == "win32":
            self._read_windows()
        else:
            self._read_unix()

    def _read_unix(self) -> None:
        if not sys.stdin or not sys.stdin.isatty():
            logger.info("keyboard wake: stdin is not a TTY; use the UI window or send Enter on a terminal")
            while self._running:
                time.sleep(0.2)
            return
        import termios
        import tty

        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            while self._running:
                ch = sys.stdin.read(1)
                if not ch:
                    continue
                if ch in {" ", "\n", "\r"}:
                    self.trigger()
        except Exception as exc:  # noqa: BLE001
            logger.debug("keyboard wake ended: %s", exc)
        finally:
            try:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
            except Exception:
                pass

    def _read_windows(self) -> None:
        import msvcrt

        while self._running:
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in {" ", "\r", "\n"}:
                    self.trigger()
            else:
                time.sleep(0.05)


class OpenWakeWordDetector(BaseWakeDetector):
    name = "openwakeword"

    def __init__(
        self,
        models: list[str] | None = None,
        threshold: float = 0.5,
        inference_framework: str = "onnx",
    ):
        super().__init__()
        self.models = models or ["hey_jarvis"]
        self.threshold = threshold
        self.inference_framework = inference_framework
        self._model = None
        self._buffer = bytearray()

    def start(self) -> None:
        try:
            from openwakeword.model import Model
        except ImportError as exc:
            raise RuntimeError(
                "openWakeWord is not installed. Install with: pip install 'grok-spot[wake]' "
                "or use --ptt / --wake keyboard for desktop testing."
            ) from exc
        super().start()
        self._model = Model(wakeword_models=self.models, inference_framework=self.inference_framework)
        logger.info("openWakeWord ready: %s", ", ".join(self.models))

    def feed_audio(self, pcm16: bytes, sample_rate: int) -> None:
        if not self._running or self._model is None or not pcm16:
            return
        samples = np.frombuffer(pcm16, dtype=np.int16)
        if sample_rate != 16000:
            # openWakeWord expects 16 kHz; cheap linear resample is enough for wake detection.
            duration = samples.size / float(sample_rate)
            target = max(1, int(duration * 16000))
            x_old = np.linspace(0.0, 1.0, samples.size, endpoint=False)
            x_new = np.linspace(0.0, 1.0, target, endpoint=False)
            samples = np.interp(x_new, x_old, samples.astype(np.float32)).astype(np.int16)
        self._buffer.extend(samples.tobytes())
        frame_bytes = 1280 * 2  # 80 ms at 16 kHz
        while len(self._buffer) >= frame_bytes:
            frame = np.frombuffer(bytes(self._buffer[:frame_bytes]), dtype=np.int16)
            del self._buffer[:frame_bytes]
            scores = self._model.predict(frame)
            if any(float(score) >= self.threshold for score in scores.values()):
                logger.info("wake word detected: %s", scores)
                self.trigger()
                if hasattr(self._model, "reset"):
                    self._model.reset()
                break


def build_wake_detector(
    backend: str,
    *,
    ptt: bool = False,
    keys: list[str] | None = None,
    openwakeword_cfg: dict | None = None,
) -> BaseWakeDetector:
    mode = (backend or "keyboard").lower()
    if mode in {"always_on", "always-on", "always"}:
        return AlwaysOnWakeDetector()
    if mode in {"openwakeword", "oww", "wakeword"}:
        cfg = openwakeword_cfg or {}
        return OpenWakeWordDetector(
            models=list(cfg.get("models") or ["hey_jarvis"]),
            threshold=float(cfg.get("threshold") or 0.5),
            inference_framework=str(cfg.get("inference_framework") or "onnx"),
        )
    return KeyboardWakeDetector(keys=keys, ptt=ptt or mode in {"ptt", "keyboard"})
