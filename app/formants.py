"""Formant measurement with Praat (via parselmouth) -- LPC/Burg, the phonetics standard."""

import math
from dataclasses import dataclass

import numpy as np
import parselmouth

MIN_WINDOW_SEC = 0.06


@dataclass
class Measurement:
    f1: float          # median over the middle 40% (30-70%) of the vowel
    f2: float
    f3: float | None   # same window; None if Praat found no F3
    f1_20: float | None  # median around 20% of the vowel (15-25%) -- start of a glide
    f2_20: float | None
    f1_80: float | None  # median around 80% (75-85%) -- end of a glide
    f2_80: float | None

    @property
    def glide(self) -> tuple[float, float] | None:
        """(dF1, dF2) from 20% to 80% of the vowel."""
        if None in (self.f1_20, self.f2_20, self.f1_80, self.f2_80):
            return None
        return self.f1_80 - self.f1_20, self.f2_80 - self.f2_20


def _median_at(formant, n: int, times) -> float | None:
    vals = [v for v in (formant.get_value_at_time(n, t) for t in times) if not math.isnan(v)]
    return float(np.median(vals)) if len(vals) >= max(2, len(times) // 2) else None


def measure_full(sound: parselmouth.Sound, start: float, end: float, max_formant: float,
                 glide_bounds: tuple[float, float] | None = None) -> Measurement | None:
    """F1/F2 (+F3, glide) of the vowel in [start, end]. None if F1/F2 are unmeasurable.
    glide_bounds: a tighter vowel interval (refine_bounds) for the glide's 20% / 80% points, which sit
    near the consonants and so suffer most from a rough boundary."""
    g_start, g_end = glide_bounds or (start, end)
    if end - start < MIN_WINDOW_SEC:
        mid = (start + end) / 2
        start, end = mid - MIN_WINDOW_SEC / 2, mid + MIN_WINDOW_SEC / 2
    start, end = max(start, 0.0), min(end, sound.duration)
    if end <= start:
        return None

    # the glide window stays inside [start, end] (widened short ones are shifted back in): the analysed
    # part -- and with it Praat's frame grid, hence the dot -- must not depend on it
    g_start, g_end = max(g_start, start), min(g_end, end)
    if g_end - g_start < MIN_WINDOW_SEC:
        g_len = min(MIN_WINDOW_SEC, end - start)
        g_start = min(max(start, (g_start + g_end - g_len) / 2), end - g_len)
        g_end = g_start + g_len

    pad = 0.05  # analysis context around the segment
    part = sound.extract_part(from_time=max(0.0, start - pad), to_time=min(sound.duration, end + pad),
                              preserve_times=True)
    formant = part.to_formant_burg(time_step=0.005, max_number_of_formants=5,
                                   maximum_formant=max_formant, window_length=0.025)
    dur = end - start
    at = lambda a, b, n: np.linspace(start + a * dur, start + b * dur, n)  # noqa: E731
    mid = at(0.3, 0.7, 9)
    f1s, f2s = [], []
    for t in mid:
        f1, f2 = formant.get_value_at_time(1, t), formant.get_value_at_time(2, t)
        if not (math.isnan(f1) or math.isnan(f2)):
            f1s.append(f1)
            f2s.append(f2)
    if len(f1s) < 3:
        return None
    g_dur = g_end - g_start
    g_at = lambda a, b, n: np.linspace(g_start + a * g_dur, g_start + b * g_dur, n)  # noqa: E731
    early, late = g_at(0.15, 0.25, 5), g_at(0.75, 0.85, 5)
    return Measurement(float(np.median(f1s)), float(np.median(f2s)), _median_at(formant, 3, mid),
                       _median_at(formant, 1, early), _median_at(formant, 2, early),
                       _median_at(formant, 1, late), _median_at(formant, 2, late))


def measure(sound: parselmouth.Sound, start: float, end: float, max_formant: float) -> tuple[float, float] | None:
    """Median F1/F2 over the middle 40% of [start, end]. None if unmeasurable."""
    m = measure_full(sound, start, end, max_formant)
    return (m.f1, m.f2) if m else None


def refine_bounds(sound: parselmouth.Sound, start: float, end: float, drop_db: float,
                  margin: float = 0.06) -> tuple[float, float]:
    """Tighten a rough vowel interval to the loud nucleus: the contiguous stretch around the
    intensity peak (inside [start, end]) that stays within `drop_db` of the peak, searched up to
    `margin` outside the rough interval."""
    lo, hi = max(0.0, start - margin), min(sound.duration, end + margin)
    if hi - lo < 0.05:
        return start, end
    part = sound.extract_part(from_time=max(0.0, lo - 0.05), to_time=min(sound.duration, hi + 0.05),
                              preserve_times=True)
    inten = part.to_intensity(minimum_pitch=100, time_step=0.005, subtract_mean=False)
    ts = np.array(inten.xs())
    db = inten.values[0]
    inside = (ts >= start) & (ts <= end)
    if not inside.any():
        return start, end
    peak = int(np.flatnonzero(inside)[np.argmax(db[inside])])
    floor = db[peak] - drop_db
    a = b = peak
    while a > 0 and ts[a - 1] >= lo and db[a - 1] >= floor:
        a -= 1
    while b < len(ts) - 1 and ts[b + 1] <= hi and db[b + 1] >= floor:
        b += 1
    return float(ts[a]), float(ts[b])
