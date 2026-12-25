"""Estimate heater power from AE features and test each model on a ramp left out of the fit."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .hits import band_levels
from .mistras import USB_NODE_LSB_V

BANDS_KHZ = [(1, 3), (3, 6), (6, 10), (10, 15), (15, 20), (20, 25), (25, 30), (30, 40), (40, 50), (50, 75), (75, 100)]
BAND_NAMES = [f"band_{a}_{b}" for a, b in BANDS_KHZ]


def feature_windows(run, d, hits, dta, window_s=5, min_power=35.0, gain_db=26.0) -> pd.DataFrame:
    """Power, ASL, hit rate, hit duration, water temperature rise, and band levels in fixed windows."""
    uv = USB_NODE_LSB_V / 10 ** (gain_db / 20) * 1e6
    s, out = d[d.rising], []
    th, tw = hits.TIME.to_numpy(), dta["waveform_time"]
    for a in range(0, int(s.t.max()), window_s):
        q = s[(s.t >= a) & (s.t < a + window_s)]
        if len(q) < window_s - 1 or q.power.min() < min_power:
            continue
        h, w = (th >= a) & (th < a + window_s), (tw >= a) & (tw < a + window_s)
        r = dict(run=run, t=a, power=q.power.mean(), asl=q.asl.mean(), hit_rate=q.hits.mean(), dT=(q.T_out - q.T_in).mean(),
                 log_duration=np.log10(np.median(hits.DURATION[h]) + 1) if h.any() else np.nan)
        r |= dict(zip(BAND_NAMES, band_levels(dta["waveform"][w] * uv, BANDS_KHZ) if w.any() else [np.nan] * len(BANDS_KHZ)))
        out.append(r)
    return pd.DataFrame(out)


def leave_one_ramp_out(w: pd.DataFrame, columns, model, target="power", group="run") -> np.ndarray:
    """Predict every ramp with a model fitted to the other ramps."""
    p = np.full(len(w), np.nan)
    for g in w[group].unique():
        k = (w[group] == g).to_numpy()
        p[k] = model().fit(w.loc[~k, columns], w.loc[~k, target]).predict(w.loc[k, columns])
    return p


def compare_inputs(w: pd.DataFrame, trees: int = 300) -> pd.DataFrame:
    """RMSE and R^2 of heater power for several inputs, on the windows that contain hits."""
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import LinearRegression, RidgeCV
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    def ridge():
        return make_pipeline(StandardScaler(), RidgeCV(np.logspace(-2, 3, 20)))

    def forest():
        return RandomForestRegressor(trees, min_samples_leaf=3, random_state=0)

    w = w.dropna().reset_index(drop=True)
    cases = [("Hit rate", ["hit_rate"], LinearRegression), ("ASL", ["asl"], LinearRegression), ("Spectrum, ridge", BAND_NAMES, ridge),
             ("ASL + spectrum, ridge", BAND_NAMES + ["asl"], ridge), ("All AE, random forest", BAND_NAMES + ["asl", "hit_rate", "log_duration"], forest),
             ("Water temp. rise", ["dT"], LinearRegression)]
    out = []
    for name, columns, model in cases:
        e = leave_one_ramp_out(w, columns, model) - w.power
        out.append(dict(input=name, rmse=np.sqrt((e ** 2).mean()), r2=1 - (e ** 2).sum() / ((w.power - w.power.mean()) ** 2).sum(), windows=len(w)))
    return pd.DataFrame(out)
