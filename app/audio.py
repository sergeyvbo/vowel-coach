"""Load the 16-bit PCM WAV the browser sends (no ffmpeg needed)."""

import io
import wave

import numpy as np
import parselmouth


def load_wav(data: bytes) -> parselmouth.Sound:
    with wave.open(io.BytesIO(data)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("Expected 16-bit PCM WAV")
        rate, channels = w.getframerate(), w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64)
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    return parselmouth.Sound(pcm / 32768.0, sampling_frequency=rate)


def to_16k(sound: parselmouth.Sound) -> np.ndarray:
    if sound.sampling_frequency != 16000:
        sound = sound.resample(16000)
    return sound.values[0].astype(np.float32)
