"""Synthesized timer / reminder chime."""

from __future__ import annotations

import numpy as np


def synthesize_chime(
    sample_rate: int = 24000,
    *,
    duration: float = 0.85,
    volume: float = 0.35,
) -> np.ndarray:
    """Return a short two-tone PCM16 chime as int16 samples."""
    t = np.linspace(0.0, duration, int(sample_rate * duration), endpoint=False)
    tone_a = np.sin(2 * np.pi * 880.0 * t)
    tone_b = np.sin(2 * np.pi * 1174.7 * t)
    envelope = np.exp(-3.2 * t)
    split = int(len(t) * 0.45)
    wave = np.zeros_like(t)
    wave[:split] = tone_a[:split]
    wave[split:] = tone_b[split:]
    samples = np.clip(wave * envelope * volume, -1.0, 1.0)
    return (samples * 32767.0).astype(np.int16)


def pcm16_bytes(samples: np.ndarray) -> bytes:
    return np.asarray(samples, dtype=np.int16).tobytes()
