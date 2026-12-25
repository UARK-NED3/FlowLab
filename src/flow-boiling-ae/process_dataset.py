"""Reduce the microchannel flow-boiling dataset (doi:10.5281/zenodo.25616782) from the raw files.

usage: python process_dataset.py <dataset folder> <output folder> [--part ramps images settings power] [--workers 4]

The parts can run separately. ``images`` and ``power`` read the output of ``ramps``.
Source files are only read.
"""
from __future__ import annotations

import argparse
import re
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from flowlab_ae import hits as hd
from flowlab_ae import images, loop, mistras, onset, power, ramps, thermal

MANIFOLD = {"29": 500, "30": 500, "31": 500}
STRAIGHT = {"61b": 400, "62": 400, "63": 400, "64": 350, "65": 350, "66a": 350, "67b": 500, "68": 500, "69": 500}
OUTLET = np.s_[130:470, 396:512]     # window downstream of the manifold heat sink, pixels
STRAIGHT_MAX_RATE = 218.0            # maximum hit rate of the straight-channel ramps, 1/s
WAVEFORM_OFFSET_S = 0.942            # start of the FL-121 waveform on the clock of its hit file
SETTINGS = {                         # threshold (dB), HDT, HLT, maximum duration, minimum interval (us)
    "derived_21dB": (21, 200, 300, 1e6, 0),
    "derived_30dB_4p4ms": (30, 200, 300, 1e6, 4400),
    "derived_40dB_56p9ms": (40, 800, 1000, 5e4, 56900),
}


def ramp_files(root, run):
    if run in MANIFOLD:
        f = root / f"RawData/Manifold/FL-{run}/FL-{run}"
        return dict(hit_file=f"{f}_AE.TXT", psu_file=f"{f}_HeaterPSUData.csv", lvm_file=f"{f}.lvm", dta_file=f"{f}.DTA")
    f = root / f"RawData/StraightChannel/FL-{run}/FL-{run}"
    return dict(hit_file=f"{f}_AE_hits.TXT", psu_file=f"{f}_PSU.csv", lvm_file=f"{f}.lvm", time_file=f"{f}_AE_TDD.TXT")


def one_ramp(args):
    root, out, run = args
    d, h = ramps.load_ramp(**ramp_files(root, run))
    d.round(4).to_csv(out / f"time_series_FL-{run}.csv", index=False)
    man = run in MANIFOLD
    s = ramps.power_steps(d)
    s.insert(0, "run", run), s.insert(1, "heat_sink", "manifold" if man else "straight"), s.insert(2, "nominal_flow", (MANIFOLD | STRAIGHT)[run])
    dt = ramps.hit_intervals(h, d, 80, 120 if man else np.inf)
    base = d.asl[d.rising & (d.power >= 30) & (d.power < 40)].mean()
    i = onset.time_onset(d.asl, base, 3, valid=(d.power >= 30).to_numpy())
    return s, dict(run=run, median_interval_ms=np.median(dt), intervals=len(dt), share_54_60ms=np.mean((dt > 54) & (dt < 60)),
                   asl_onset_s=i, asl_onset_power=d.power[i])


def run_ramps(root, out, workers):
    c = []
    for f in sorted((root / "RawData/HeatLossCalibration").glob("*.lvm")):
        mv, ma = map(int, re.findall(r"(\d+)m[VA]", f.name))
        c.append(dict(power=mv * ma * 1e-6, T_heater=loop.read_lvm(f)[1].T_heater.mean()))
    c = pd.DataFrame(c)
    a, t0 = thermal.fit_heat_loss(c.T_heater, c.power)
    c["fit"] = thermal.heat_loss(c.T_heater, a, t0)
    c.round(4).to_csv(out / "heat_loss_calibration.csv", index=False)
    print(f"Q_loss = {a:.4f} (T_heater - {t0:.2f}) W, largest residual {(c.power - c.fit).abs().max():.3f} W")

    with ProcessPoolExecutor(workers) as pool:
        r = list(pool.map(one_ramp, [(root, out, k) for k in (*MANIFOLD, *STRAIGHT)]))
    s = pd.concat([x[0] for x in r], ignore_index=True)
    s["q_loss"] = thermal.heat_loss(s.T_heater, a, t0)
    s["quality_pct"] = 100 * thermal.equilibrium_quality(s.power, s.q_loss, s["flow"], s.T_in)
    s.round(4).to_csv(out / "power_steps.csv", index=False)
    t = pd.DataFrame([x[1] for x in r])
    t.round(4).to_csv(out / "ramp_summary.csv", index=False)
    print(t.round(3).to_string(index=False))


def one_image_run(args):
    import tifffile

    root, run = args
    man = run in MANIFOLD
    folder = root / f"HighSpeedImages/{'Manifold' if man else 'StraightChannel'}/FL-{run}"
    b = pd.read_csv(folder / f"FL-{run}_bursts.csv")
    with ThreadPoolExecutor(4) as pool:
        s = np.array(list(pool.map(lambda f: images.burst_std(tifffile.imread(folder / f)), b.file)))
    b.insert(0, "run", run)
    if man:
        b["moving_pixel_fraction_pct"] = [images.moving_pixel_fraction(x, OUTLET) for x in s]
    else:
        rows = images.channel_rows(s[-18:])
        b["active_channel_length_pct"] = [images.active_channel_length(x, rows) for x in s]
    return b


def run_images(root, out, workers):
    with ProcessPoolExecutor(workers) as pool:
        b = list(pool.map(one_image_run, [(root, k) for k in (*MANIFOLD, *STRAIGHT)]))
    m = pd.concat(b[:3], ignore_index=True)
    m.round(4).to_csv(out / "moving_pixel_fraction_manifold.csv", index=False)
    c = pd.concat(b[3:], ignore_index=True)
    c = c.groupby(["run", "heater_power_w"], sort=False).active_channel_length_pct.mean().reset_index()
    s = pd.read_csv(out / "power_steps.csv", dtype={"run": str})
    s = s[s.heat_sink == "straight"].copy()
    s["step"], c["step"] = s.groupby("run").power.rank().astype(int), c.groupby("run").heater_power_w.rank().astype(int)
    s = s.merge(c[["run", "step", "active_channel_length_pct"]], on=["run", "step"])
    s.round(4).to_csv(out / "straight_channel_steps.csv", index=False)
    o = []
    for run, q in s.groupby("run", sort=False):
        o.append(dict(run=run, nominal_flow=q.nominal_flow.iloc[0], hit_rate=onset.step_onset(q.power, q.hit_rate, .1 * STRAIGHT_MAX_RATE),
                      asl=onset.step_onset(q.power, q.asl, q.asl[q.power < 42].mean() + 3), visible_vapor=onset.step_onset(q.power, q.active_channel_length_pct, 1)))
    o = pd.DataFrame(o)
    o.round(3).to_csv(out / "onset_power.csv", index=False)
    print(o.groupby("nominal_flow")[["hit_rate", "asl", "visible_vapor"]].mean().round(1).to_string())
    from scipy.stats import spearmanr
    q = s[s.power > 80]
    print("above 80 W, ASL rank correlation with quality %.2f, power %.2f" % (spearmanr(q.asl, q.quality_pct)[0], spearmanr(q.asl, q.power)[0]))


def run_settings(root, out, workers):
    f = root / "RawData/AcquisitionSettings"
    o = []
    for run in ("121", "123", "128", "130", "132"):
        t = mistras.read_dta(f / "FL-123/FL-123.DTA", None)["hit_time"] if run == "123" else mistras.read_hits(f / f"FL-{run}/FL-{run}_hits.TXT").TIME.to_numpy()
        if run == "121":
            t = t[(t >= 100) & (t < 138)]     # vigorous boiling
        o.append(dict(run=run, median_interval_ms=np.median(np.diff(t)) * 1e3))
    print(pd.DataFrame(o).round(1).to_string(index=False))
    pd.DataFrame(o).round(3).to_csv(out / "hit_intervals_settings.csv", index=False)

    x = np.load(f / "FL-121/FL-121_waveform_int16.npy").astype("f4") * mistras.STREAM_LSB_V
    t0 = float(pd.read_json(f / "FL-121/FL-121_waveform.json", typ="series")["first_sample_time_s"]) + WAVEFORM_OFFSET_S
    logged = mistras.read_hits(f / "FL-121/FL-121_hits.TXT").TIME
    td = mistras.read_time_data(f / "FL-121/FL-121_time.TXT")
    n = int(t0 + len(x) / 1e6)
    d = pd.DataFrame({"t": np.arange(n), "asl": td.ASL.groupby(np.floor(td.TIME - 1e-6).astype(int)).mean().reindex(range(n)), "DAQ_logged": hd.hit_rate(logged, n)})
    for name, (thr, hdt, hlt, longest, dead) in SETTINGS.items():
        h = hd.detect_hits(x, thr, hdt, hlt, longest, min_interval_us=dead)
        d[name] = hd.hit_rate(h[:, 0] / 1e6 + t0, n)
        print(name, len(h), "hits")
    print("DAQ-logged", len(logged), "hits")
    d = d[d.t >= 1]
    d.round(3).to_csv(out / "hit_settings_FL-121.csv", index=False)


def one_window_run(args):
    root, out, run = args
    f = ramp_files(root, run)
    d = pd.read_csv(out / f"time_series_FL-{run}.csv")
    return power.feature_windows(run, d, mistras.read_hits(f["hit_file"]), mistras.read_dta(f["dta_file"]))


def run_power(root, out, workers):
    with ProcessPoolExecutor(workers) as pool:
        w = pd.concat(pool.map(one_window_run, [(root, out, k) for k in MANIFOLD]), ignore_index=True)
    from sklearn.linear_model import LinearRegression
    for c in ("asl", "hit_rate"):     # each ramp is predicted by a fit to the other two
        w[f"power_from_{c}"] = power.leave_one_ramp_out(w, [c], LinearRegression)
    w.round(5).to_csv(out / "manifold_windows.csv", index=False)
    e = power.compare_inputs(w)
    e.round(3).to_csv(out / "power_estimation.csv", index=False)
    print(e.round(2).to_string(index=False))


if __name__ == "__main__":
    parts = dict(ramps=run_ramps, images=run_images, settings=run_settings, power=run_power)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dataset", type=Path), p.add_argument("output", type=Path)
    p.add_argument("--part", nargs="+", choices=list(parts), default=list(parts))
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    for k in a.part:
        print(f"== {k}", flush=True)
        parts[k](a.dataset, a.output, a.workers)
