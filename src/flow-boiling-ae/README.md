# Flow Boiling with Acoustic Emission

Python tools for heater-power ramps recorded with acoustic emission (AE),
flow-loop instruments, and a high-speed camera.

## Modules

| Module | Use |
| --- | --- |
| `flowlab_ae.mistras` | Read AEwin hit and time exports, USB AE Node `.DTA` files, and exported waveform streams |
| `flowlab_ae.loop` | Read LabVIEW `.lvm` files and PSCS power logs, and calculate the flow rate from flow-meter pulses |
| `flowlab_ae.ramps` | Align one ramp on the AE clock, average power steps, and calculate hit intervals |
| `flowlab_ae.hits` | Detect hits in a waveform for chosen settings, and calculate the hit rate, signal level, and band levels |
| `flowlab_ae.onset` | Onset of boiling in power steps and in time series |
| `flowlab_ae.thermal` | Heat loss, energy balance, and equilibrium quality |
| `flowlab_ae.images` | Moving vapor from short bursts of frames, and `.cine` reading |
| `flowlab_ae.power` | Heater power from AE inputs, tested on ramps left out of the fit |

## Install and test

```text
cd src/flow-boiling-ae
pip install -r requirements.txt
python -m unittest discover -s tests
```

Reading `.cine` files also needs `pycine`.

## Process the dataset

Download the dataset from
[doi:10.5281/zenodo.25616782](https://doi.org/10.5281/zenodo.25616782), then run:

```text
python process_dataset.py <dataset folder> <output folder>
```

Use `--part ramps`, `images`, `settings`, or `power` to run one part. Run `ramps`
first, because `images` and `power` use its output. The `settings` part holds a
149 s waveform in memory and needs about 2 GB.

## Use with other tests

```python
from flowlab_ae import onset, ramps

d, hits = ramps.load_ramp("FL-1_hits.TXT", "FL-1_PSU.csv", "FL-1.lvm", time_file="FL-1_time.TXT")
steps = ramps.power_steps(d)
baseline = steps.asl[steps.power < 42].mean()      # choose steps without boiling
print(onset.step_onset(steps.power, steps.asl, baseline + 3))
```

Apply another threshold to a stored waveform:

```python
from flowlab_ae import hits, mistras

x, t0 = mistras.read_stream_csv("waveform_folder")
h = hits.detect_hits(x * mistras.STREAM_LSB_V, threshold_db=40, hdt_us=200, hlt_us=300, max_duration_us=16000)
```

## Limits

- The default heat-loss coefficients apply only to the straight-milled aluminum
  heat sink between 34 and 153 degC.
- `.DTA` decoding covers the hit time, ASL, and stored waveforms of the USB AE Node.
  Use AEwin exports for all other fields.
- The image coordinates in `process_dataset.py` and the defaults in
  `flowlab_ae.images` belong to the camera view of the dataset.
- Power estimates need a new calibration for each flow rate and sensor installation.
