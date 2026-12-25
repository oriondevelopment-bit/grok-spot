"""Audio I/O abstraction over sounddevice / PortAudio."""

from __future__ import annotations

import logging
import queue
import threading
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

logger = logging.getLogger("grok_spot.audio")


def list_devices() -> list[dict[str, Any]]:
    try:
        import sounddevice as sd
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"sounddevice is unavailable: {exc}") from exc
    devices = []
    for index, info in enumerate(sd.query_devices()):
        devices.append(
            {
                "index": index,
                "name": info.get("name"),
                "max_input_channels": info.get("max_input_channels"),
                "max_output_channels": info.get("max_output_channels"),
                "default_samplerate": info.get("default_samplerate"),
            }
        )
    return devices


def rms_level(pcm16: bytes) -> float:
    if not pcm16:
        return 0.0
    samples = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32)
    if samples.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(samples / 32768.0))))
    return max(0.0, min(1.0, rms * 4.0))


def apply_gain(pcm16: bytes, gain: float) -> bytes:
    if gain >= 0.999:
        return pcm16
    samples = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32)
    scaled = np.clip(samples * gain, -32768, 32767).astype(np.int16)
    return scaled.tobytes()


@dataclass
class AudioConfig:
    sample_rate: int = 24000
    channels: int = 1
    block_ms: int = 40
    input_device: int | str | None = None
    output_device: int | str | None = None
    mute_mic_while_speaking: bool = True
    duck_while_speaking: bool = True
    duck_gain: float = 0.15


class AudioIO:
    """Full-duplex PCM16 capture and playback with echo-safe mute/ducking."""

    def __init__(self, config: AudioConfig):
        self.config = config
        self._input_queue: queue.Queue[bytes] = queue.Queue(maxsize=64)
        self._output_queue: queue.Queue[bytes] = queue.Queue(maxsize=128)
        self._stream = None
        self._running = False
        self._speaking = False
        self._hardware_muted = False
        self._lock = threading.Lock()
        self.last_input_level = 0.0
        self.last_output_level = 0.0
        self._on_input: Callable[[bytes], None] | None = None

    @property
    def block_frames(self) -> int:
        return max(1, int(self.config.sample_rate * self.config.block_ms / 1000))

    def set_speaking(self, speaking: bool) -> None:
        with self._lock:
            self._speaking = speaking

    def set_hardware_muted(self, muted: bool) -> None:
        with self._lock:
            self._hardware_muted = muted

    def start(self, on_input: Callable[[bytes], None] | None = None) -> None:
        import sounddevice as sd

        self._on_input = on_input
        self._running = True

        def callback(indata, outdata, frames, time_info, status):  # noqa: ANN001
            if status:
                logger.debug("audio status: %s", status)
            captured = bytes(indata)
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
            try:
                self._input_queue.put_nowait(processed)
            except queue.Full:
                try:
                    self._input_queue.get_nowait()
                except queue.Empty:
                    pass
            playback = self._next_output(frames * self.config.channels * 2)
            self.last_output_level = rms_level(playback)
            outdata[:] = np.frombuffer(playback, dtype=np.int16).reshape(outdata.shape)

        self._stream = sd.Stream(
            samplerate=self.config.sample_rate,
            channels=self.config.channels,
            dtype="int16",
            blocksize=self.block_frames,
            device=(self.config.input_device, self.config.output_device),
            callback=callback,
        )
        self._stream.start()

    def _next_output(self, nbytes: int) -> bytes:
        chunks: list[bytes] = []
        remaining = nbytes
        while remaining > 0:
            try:
                chunk = self._output_queue.get_nowait()
            except queue.Empty:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) < nbytes:
            data += b"\x00" * (nbytes - len(data))
        elif len(data) > nbytes:
            extra = data[nbytes:]
            data = data[:nbytes]
            try:
                self._output_queue.put_nowait(extra)
            except queue.Full:
                pass
        return data

    def read(self, timeout: float = 0.1) -> bytes | None:
        try:
            return self._input_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def play(self, pcm16: bytes) -> None:
        if not pcm16:
            return
        try:
            self._output_queue.put_nowait(pcm16)
        except queue.Full:
            try:
                self._output_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._output_queue.put_nowait(pcm16)
            except queue.Full:
                pass

    def clear_playback(self) -> None:
        while True:
            try:
                self._output_queue.get_nowait()
            except queue.Empty:
                break

    def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self.clear_playback()


class NullAudioIO(AudioIO):
    """Silent stand-in for tests and headless environments without PortAudio."""

    def start(self, on_input: Callable[[bytes], None] | None = None) -> None:
        self._running = True
        self._on_input = on_input

    def stop(self) -> None:
        self._running = False
        self.clear_playback()
