"""Readers for MISTRAS / Physical Acoustics files (USB AE Node and EasyAE).

Times are in seconds from the start of the AE test. Column positions differ
between AEwin versions, so ASCII exports are read by their header names.
"""
from __future__ import annotations

import re
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

TOT_TICK_S = 0.25e-6            # time-of-test counter in .DTA files
USB_NODE_LSB_V = 10 / 32768     # stored hit waveforms, V per count after the preamplifier
STREAM_LSB_V = 6.103515625e-5   # EasyAE waveform stream, V per count after the preamplifier


def read_start_time(path) -> datetime:
    """Wall-clock start time printed at the top of a hit-data or time-data export."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                return datetime.strptime(line.strip(), "%a %b %d %H:%M:%S %Y")
            except ValueError:
                continue
    raise ValueError(f"no start time found in {path}")


def _header(line: str) -> list[str]:
    names = line.replace("SIG STRNGTH", "SIG-STRENGTH").split()
    return ["TIME" if n.startswith("SSSS") else n for n in names]


def read_hits(path) -> pd.DataFrame:
    """Read a hit-data export. TIME is in s, RISE and DURATION in us, AMP and ASL in dB."""
    names, rows = None, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if names is None:
                if "SSSS" in line and "DURATION" in line:
                    names = _header(line)
            elif re.match(r"\s*1\s+\d+\.\d+\s", line):
                values = line.split()
                if len(values) == len(names):
                    rows.append(values)
    if names is None:
        raise ValueError(f"no hit-data header found in {path}")
    return pd.DataFrame(rows, columns=names).astype(float)


def read_time_data(path) -> pd.DataFrame:
    """Read a time-data export (time-driven RMS, ASL, threshold, absolute energy)."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    names = re.search(r"CH:\[(.*?)\]", text)
    if names is None:
        raise ValueError(f"no time-data header found in {path}")
    t = [float(x) for x in re.findall(r"^\s*2\s+(\d+\.\d+)", text, re.M)]
    v = [[float(x) for x in g.split()] for g in re.findall(r"^\s*1:\[(.*?)\]", text, re.M)]
    n = min(len(t), len(v))
    d = pd.DataFrame(v[:n], columns=names.group(1).split())
    d.insert(0, "TIME", t[:n])
    return d


def _messages(data: bytes):
    p = 0
    while p + 3 <= len(data):
        length = data[p] | data[p + 1] << 8
        if length == 0:
            return
        yield data[p + 2], data[p + 3:p + 2 + length]
        p += 2 + length


def read_dta(path, waveform_samples: int | None = 7168) -> dict:
    """Read hit times, time-driven ASL, and stored hit waveforms from a USB AE Node .DTA file.

    Only the fields listed here are decoded. They were checked against AEwin exports
    of the same tests. Returns ``hit_time`` (s), ``time_data`` (TIME in s and ASL in
    dB), ``waveform`` (int16 counts, one row per hit), and ``waveform_time`` (s).
    """
    def tot(body):
        return int.from_bytes(body[:6], "little") * TOT_TICK_S

    hit, time, wave, wave_time = [], [], [], []
    nbytes = 2 * (waveform_samples or 0)
    for ident, body in _messages(Path(path).read_bytes()):
        if ident == 1:
            hit.append(tot(body))
        elif ident == 2:
            time.append((tot(body), body[-1]))
        elif ident == 173 and nbytes and len(body) > nbytes:
            wave.append(np.frombuffer(body[-nbytes:], "<i2"))
            wave_time.append(hit[-1] if hit else np.nan)
    return dict(
        hit_time=np.array(hit),
        time_data=pd.DataFrame(time, columns=["TIME", "ASL"]).astype(float),
        waveform=np.array(wave, dtype="i2").reshape(len(wave), waveform_samples or 0),
        waveform_time=np.array(wave_time),
    )


def _stream_part(path):
    first = int(re.search(r"_(\d+)_\d+\.csv$", str(path)).group(1))
    with open(path) as f:
        t0 = float(next(x for x in f if re.match(r"\s*-?\d*\.\d+\s*,", x)).split(",")[0])
    v = np.loadtxt(path, delimiter=",", skiprows=12, usecols=1, ndmin=1)
    counts = np.round(v / STREAM_LSB_V)
    if np.abs(v - counts * STREAM_LSB_V).max() > 0.02 * STREAM_LSB_V:
        raise ValueError(f"{path} is not on the expected {STREAM_LSB_V} V grid")
    return first, t0, counts.astype("i2")


def read_stream_csv(folder, fs: float = 1e6, workers: int = 4):
    """Join the CSV files of one waveform stream and check that no samples are missing.

    Returns the signal as int16 counts and the time of its first sample relative to
    the trigger. Multiply by ``STREAM_LSB_V`` for volts after the preamplifier.
    """
    files = sorted(Path(folder).glob("STREAM*.csv"))
    if not files:
        raise FileNotFoundError(f"no STREAM*.csv files in {folder}")
    with ProcessPoolExecutor(workers) as pool:
        parts = sorted(pool.map(_stream_part, files), key=lambda r: r[0])
    n, t0 = 0, parts[0][1]
    for first, t, y in parts:
        if first != n or abs(t - t0 - first / fs) > 10 / fs:
            raise ValueError(f"gap in the waveform stream at sample {n}")
        n += len(y)
    return np.concatenate([p[2] for p in parts]), t0
