"""Hit detection, hit rate, and average signal level from an AE waveform.

A hit starts when the signal magnitude reaches the threshold. It ends when no
crossing occurs within the hit definition time (HDT), or at the maximum duration.
A new hit can start after the hit lockout time (HLT). ``min_interval`` represents
the time an acquisition unit needs before it can record the next hit.
All settings are in microseconds and levels are in dB relative to 1 uV at the sensor.
"""
from __future__ import annotations

import numpy as np


def threshold_volts(level_db: float, gain_db: float = 26.0) -> float:
    return 1e-6 * 10 ** ((level_db + gain_db) / 20)


def detect_hits(x, threshold_db, hdt_us, hlt_us, max_duration_us, *, min_interval_us=0.0,
                gain_db=26.0, fs=1e6) -> np.ndarray:
    """Return an (n, 2) array with the start time and duration of each hit in us.

    ``x`` is the voltage after the preamplifier. The duration is the time from the
    first to the last threshold crossing of the hit.
    """
    c = np.flatnonzero(np.abs(x) >= threshold_volts(threshold_db, gain_db)) / fs * 1e6
    if len(c) == 0:
        return np.zeros((0, 2))
    breaks = np.flatnonzero(np.diff(c) > hdt_us)   # last crossing before each quiet gap
    out, i = [], 0
    while i < len(c):
        start = c[i]
        j = np.searchsorted(breaks, i)
        last = c[breaks[j]] if j < len(breaks) else c[-1]
        if last - start + hdt_us >= max_duration_us:
            duration, close = max_duration_us, start + max_duration_us
        else:
            duration, close = last - start, last + hdt_us
        out.append((start, duration))
        i = np.searchsorted(c, max(close + hlt_us, start + min_interval_us))
    return np.array(out)


def hit_rate(times, duration_s: float, bin_s: float = 1.0) -> np.ndarray:
    """Hits per second in consecutive bins from t = 0 to ``duration_s``."""
    n = int(np.floor(duration_s / bin_s + 1e-9))
    return np.histogram(times, np.arange(n + 1) * bin_s)[0] / bin_s


def signal_level_db(x, gain_db: float = 26.0) -> float:
    """RMS voltage in dB relative to 1 uV at the sensor, the ASL definition in the user guide."""
    return 20 * np.log10(np.sqrt(np.mean(np.square(x, dtype=float))) / 1e-6) - gain_db


def band_levels(waveforms_uv, bands_khz, fs=1e6, nperseg=1024) -> np.ndarray:
    """Mean band level in dB re 1 uV^2 for a set of hit waveforms (one per row, uV at the sensor)."""
    x = np.atleast_2d(waveforms_uv).astype(float)
    x = x - x.mean(1, keepdims=True)
    w = np.hanning(nperseg)
    n = x.shape[1] // nperseg
    s = sum(np.abs(np.fft.rfft(x[:, i * nperseg:(i + 1) * nperseg] * w, axis=1)) ** 2 for i in range(n)) / n
    s = s.mean(0) * 2 / ((w ** 2).sum() * nperseg)
    f = np.fft.rfftfreq(nperseg, 1 / fs) / 1e3
    return np.array([10 * np.log10(s[(f >= a) & (f < b)].sum()) for a, b in bands_khz])
