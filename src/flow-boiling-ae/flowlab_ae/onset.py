"""Onset criteria for power steps and for time series."""
from __future__ import annotations

import numpy as np


def step_onset(power, value, limit, consecutive: int = 3) -> float:
    """Power of the first step that exceeds ``limit`` and stays above it for ``consecutive`` steps."""
    order = np.argsort(power)
    p, above = np.asarray(power, float)[order], np.asarray(value, float)[order] > limit
    for i in range(len(p)):
        if above[i:i + consecutive].all():
            return float(p[i])
    return float("nan")


def time_onset(value, baseline, rise, window: int = 20, share: float = 0.9, valid=None) -> int | None:
    """Index of the first sample from which ``value`` exceeds ``baseline + rise`` in ``share`` of the window."""
    above = np.asarray(value, float) > baseline + rise
    for i in range(len(above) - window):
        if (valid is None or valid[i]) and above[i:i + window].mean() >= share:
            return i
    return None
