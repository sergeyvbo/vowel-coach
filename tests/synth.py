"""Synthetic vowels with known formants (source-filter: glottal pulse train through resonators)."""

import io
import math
import wave

import numpy as np
import parselmouth

SR = 16000
BANDWIDTHS = (80.0, 100.0, 150.0, 200.0, 250.0)
F5 = 4500.0  # without energy up here Praat's 5-formant fit invents a spurious formant between F1 and F3


def _resonate(x: np.ndarray, freqs: np.ndarray, bw: float) -> np.ndarray:
    """Second-order (Klatt) resonator whose centre frequency may change every sample."""
    t = 1.0 / SR
    c = -math.exp(-2 * math.pi * bw * t)
    b = 2 * math.exp(-math.pi * bw * t) * np.cos(2 * math.pi * freqs * t)
    a = 1 - b - c
    y = np.zeros_like(x)
    y1 = y2 = 0.0
    for n in range(len(x)):
        y0 = a[n] * x[n] + b[n] * y1 + c * y2
        y[n], y2, y1 = y0, y1, y0
    return y


def vowel(formants: list[tuple[float, float]], dur: float, f0: float = 110.0, gain_db: float = 0.0) -> np.ndarray:
    """`formants`: (start Hz, end Hz) per formant, F1..F4 (F5 added), moving linearly over `dur` seconds."""
    formants = list(formants) + [(F5, F5)] * (5 - len(formants))
    n = int(dur * SR)
    src = np.zeros(n)
    src[:: int(SR / f0)] = 1.0
    src = np.convolve(src, np.exp(-np.arange(40) / 8.0))[:n]  # soften the pulses (spectral tilt)
    out = src
    for (f_a, f_b), bw in zip(formants, BANDWIDTHS):
        out = _resonate(out, np.linspace(f_a, f_b, n), bw)
    out /= np.max(np.abs(out)) + 1e-12
    ramp = min(n // 2, int(0.01 * SR))  # 10 ms fades: no clicks
    env = np.ones(n)
    env[:ramp], env[n - ramp:] = np.linspace(0, 1, ramp), np.linspace(1, 0, ramp)
    return 0.5 * 10 ** (gain_db / 20) * out * env


def steady(f1: float, f2: float, dur: float = 0.3, f3: float = 2500.0, f4: float = 3500.0, **kw) -> np.ndarray:
    return vowel([(f1, f1), (f2, f2), (f3, f3), (f4, f4)], dur, **kw)


def silence(dur: float) -> np.ndarray:
    return np.zeros(int(dur * SR))


def sound(*parts: np.ndarray) -> parselmouth.Sound:
    x = np.concatenate(parts)
    x = x + 1e-4 * np.random.default_rng(0).standard_normal(len(x))  # a little noise, like a real mic
    return parselmouth.Sound(x, sampling_frequency=SR)


def wav_bytes(snd: parselmouth.Sound) -> bytes:
    pcm = (np.clip(snd.values[0], -1, 1) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(snd.sampling_frequency))
        w.writeframes(pcm.tobytes())
    return buf.getvalue()
