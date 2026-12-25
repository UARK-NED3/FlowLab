"""Combine heater power, flow-loop data, and AE data of one power ramp on the AE clock."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import loop, mistras


def load_ramp(hit_file, psu_file, lvm_file, time_file=None, dta_file=None):
    """Return a table with one row per second and the hit table.

    ASL is read from the time-data export or, when it is missing, from the .DTA file.
    ``rising`` marks the part of the ramp up to the maximum power.
    """
    t0 = mistras.read_start_time(hit_file)
    hits = mistras.read_hits(hit_file)
    td = mistras.read_time_data(time_file) if time_file else mistras.read_dta(dta_file, None)["time_data"]
    n = int(td.TIME.iloc[-1])
    sec = np.arange(n)

    start, s, p = loop.read_psu(psu_file)
    s = s + (start - t0).total_seconds()
    peak = int(np.argmax(np.where((s >= 0) & (s < td.TIME.iloc[-1]), p, -1)))
    d = pd.DataFrame({"t": sec, "power": p[np.clip(np.searchsorted(s, sec, "right") - 1, 0, len(p) - 1)]})
    d["rising"] = sec <= s[peak]

    # a time-data value describes the interval that ends at its time stamp
    d["asl"] = td.ASL.groupby(np.floor(td.TIME - 1e-6).astype(int)).mean().reindex(sec).to_numpy()
    d["hits"] = np.bincount(np.floor(hits.TIME).astype(int), minlength=n)[:n]

    start, v = loop.read_lvm(lvm_file)
    t = v.t.to_numpy() + (start - t0).total_seconds()
    g = v.groupby(np.floor(t).astype(int))[["T_heater", "T_in", "T_out"]].mean()
    g["flow"] = loop.flow_rate(t, v.V_flow, g.index.to_numpy() + .5)
    g = g.iloc[:-6]   # the flow window is incomplete at the end of the file
    return d.join(g, on="t"), hits


def power_steps(d: pd.DataFrame, change_w=1.5, min_s=12, last_s=25, min_power=20.0) -> pd.DataFrame:
    """Average the end of every power step (last 25 s, or last 60% of a shorter step)."""
    d = d[d.rising & d["flow"].notna()]
    out = []
    for _, q in d.groupby((d.power.diff().abs() > change_w).cumsum()):
        if len(q) < min_s or q.power.mean() < min_power:
            continue
        q = q.iloc[-min(last_s, int(.6 * len(q))):]
        r = q[["t", "power", "T_heater", "T_in", "T_out", "flow", "asl"]].mean()
        r["hit_rate"] = q.hits.mean()
        out.append(r)
    return pd.DataFrame(out).reset_index(drop=True)


def hit_intervals(hits: pd.DataFrame, d: pd.DataFrame | None = None, low=80.0, high=np.inf) -> np.ndarray:
    """Time between hit starts in ms, limited to rising power between ``low`` and ``high`` if a ramp is given."""
    t = hits.TIME.to_numpy()
    dt = np.diff(t) * 1e3
    if d is None:
        return dt
    i = np.clip(np.floor(t[:-1]).astype(int), 0, len(d) - 1)
    p, up = d.power.to_numpy()[i], d.rising.to_numpy()[i]
    return dt[up & (p >= low) & (p < high)]
