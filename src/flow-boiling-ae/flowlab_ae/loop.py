"""Readers for LabVIEW flow-loop files and PSCS heater-power logs."""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

K_FACTOR = 22000.0   # flow-meter pulses per liter (BV1000TRN025B)
CHANNELS = {         # channel names used in the 2024 and 2025 LabVIEW programs
    "t": ("X_Value",),
    "T_heater": ("ai0", "Test Section Heater"),
    "T_inline": ("ai1", "Inline Heater"),
    "T_in": ("Inlet Temp",),
    "T_out": ("Outlet Temp",),
    "V_flow": ("Flow Rate",),
}


def read_lvm(path) -> tuple[datetime, pd.DataFrame]:
    """Read temperatures and the flow-meter voltage. Returns the start time and the data.

    The start time comes from the channel header. The file header can keep the time
    at which the LabVIEW program was opened.
    """
    skip, date, clock = 0, None, None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            skip += 1
            if line.startswith("Date\t"):
                date = line.split("\t")[1].strip()
            elif line.startswith("Time\t"):
                clock = line.split("\t")[1].strip()
            elif line.startswith("X_Value"):
                names = line.rstrip("\n").split("\t")
                break
        else:
            raise ValueError(f"no data header found in {path}")
    hms, _, frac = clock.partition(".")
    start = datetime.strptime(f"{date} {hms}", "%Y/%m/%d %H:%M:%S").replace(microsecond=int(frac[:6].ljust(6, "0") or 0))
    use = [next(i for i, n in enumerate(names) if any(k in n for k in keys)) for keys in CHANNELS.values()]
    d = pd.read_csv(path, sep="\t", skiprows=skip, header=None, usecols=use, dtype=float, on_bad_lines="skip")[use]
    d.columns = list(CHANNELS)
    return start, d.iloc[:-1]   # the last line can be incomplete


def flow_rate(t, v, at, window_s: float = 10.0, level_v: float = 2.5) -> np.ndarray:
    """Flow rate in mL/min from rising edges of the flow-meter pulse in a centered window."""
    high = np.asarray(v) >= level_v
    edge = np.asarray(t)[1:][high[1:] & ~high[:-1]]
    at, h = np.asarray(at, float), window_s / 2
    n = np.searchsorted(edge, at + h) - np.searchsorted(edge, at - h)
    return n / window_s * 60 / K_FACTOR * 1000


def read_psu(path) -> tuple[datetime, np.ndarray, np.ndarray]:
    """Read a PSCS log. Returns the start time, sample times in s, and heater power VI in W."""
    start = period = None
    rec = []
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            key, _, value = line.strip().partition(":")
            if key == "StartTime":
                for fmt in ("%B %d, %Y %I:%M:%S %p", "%b %d, %Y %I:%M:%S %p"):
                    try:
                        start = datetime.strptime(value.strip(), fmt)
                    except ValueError:
                        continue
            elif key == "Sampling":
                period = float(value.strip().upper().rstrip("S"))
            elif key == "Rec":
                rec.append([float(x) for x in value.split(",")[:3]])
    if start is None or period is None or not rec:
        raise ValueError(f"{path} is not a complete PSCS log")
    r = np.array(rec)
    return start, r[:, 0] * period, r[:, 1] * r[:, 2] * 1e-6   # mV and mA
