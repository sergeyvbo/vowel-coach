"""F1/F2 measurement with Praat (via parselmouth) -- LPC/Burg, the phonetics standard."""

import math

import numpy as np
import parselmouth

MIN_WINDOW_SEC = 0.06


def measure(sound: parselmouth.Sound, start: float, end: float, max_formant: float) -> tuple[float, float] | None:
    """Median F1/F2 over the middle 40% of [start, end]. None if unmeasurable."""
    if end - start < MIN_WINDOW_SEC:
        mid = (start + end) / 2
        start, end = mid - MIN_WINDOW_SEC / 2, mid + MIN_WINDOW_SEC / 2
    start, end = max(start, 0.0), min(end, sound.duration)
    if end <= start:
        return None

    pad = 0.05  # analysis context around the segment
    part = sound.extract_part(from_time=max(0.0, start - pad), to_time=min(sound.duration, end + pad),
                              preserve_times=True)
    formant = part.to_formant_burg(time_step=0.005, max_number_of_formants=5,
                                   maximum_formant=max_formant, window_length=0.025)
    dur = end - start
    times = np.linspace(start + 0.3 * dur, start + 0.7 * dur, 9)
    f1s, f2s = [], []
    for t in times:
        f1, f2 = formant.get_value_at_time(1, t), formant.get_value_at_time(2, t)
        if not (math.isnan(f1) or math.isnan(f2)):
            f1s.append(f1)
            f2s.append(f2)
    if len(f1s) < 3:
        return None
    return float(np.median(f1s)), float(np.median(f2s))
