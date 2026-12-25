# Multimodal Data Collection

FlowLab experiments combine thermal-hydraulic, electrical, acoustic-emission,
and vibration data streams. Each system writes its own native files, so every
test should use a shared test ID and a written acquisition sequence.

## Data Streams

| Stream | Hardware/software | Typical output |
| --- | --- | --- |
| Flow loop | LabVIEW VI with NI cDAQ-9178 and the cards listed in the [protocol](experimental-protocols.md#equipment-list) | `.lvm` |
| Heater power | BK Precision 1685B through PSCS | `.csv` |
| AE hit data | EasyAE / AEwin64 | `.DTA` converted to hit-data `.TXT` |
| AE time data | EasyAE / AEwin64 | `.DTA` converted to time-data `.TXT` |
| AE waveforms | EasyAE waveform streaming | `.WFS` converted to a series of `.csv` files (1,048,500 samples per file at 1 MS/s) |
| High-speed images | Phantom camera | `.cine` |
| Accelerometers | Raspberry Pi 4 + MCC 172, or LabVIEW workflow | `.csv`, `.lvm`, or notebook-specific input |

Use one test identifier across all files. Existing example names follow this
pattern:

```text
FL-71-flow-loop.lvm
FL-71-PSCS-power-supply.csv
FL-71_mistras-ae-primary-data.TXT
FL-71-mistras-ae-time-driven-data.TXT
FL-102-raspberryPi-accelerometer.csv
```

## Acquisition Order

The SOP uses the following start order:

```text
Flow Loop LabVIEW -> EasyAE DAQ -> Heater PSU (PSCS)
```

This order ensures that baseline flow-loop and AE measurements are already
recording when the heater-power program begins. For transient power ramps,
include a short pre-ramp baseline and post-ramp cooldown in every data stream
when possible.

## LabVIEW Flow-Loop Data

The LabVIEW VI records loop-level thermal-hydraulic data to `.lvm` files. It is
the primary source for:

- Flow-meter pulse period or flow rate.
- Inlet and outlet fluid temperatures.
- Upstream and downstream pressures.
- Pressure drop across the test section.
- Inline-heater state, inlet setpoint, and relevant control variables when
  included in the VI output.

Before a test, verify cDAQ presence in NI MAX and confirm LabVIEW Run-Time
Engine and NI-DAQmx compatibility. Start logging only after the loop is near
the intended condition unless the pre-transient approach period is part of the
experiment.

## Heater PSU Data

The BK Precision 1685B heater PSU is operated through PSCS. The PSCS data log
should be saved as CSV after every test. Record or preserve:

- Sampling period used by PSCS.
- Voltage and current channels.
- Programmed ramp or step sequence.
- Start time relative to the manual acquisition sequence.

The analysis workflow converts logged voltage and current to instantaneous
heater input power and aligns it to the LabVIEW flow-loop timeline.

## EasyAE Acquisition

Use `AEwin64 for EasyAE` for AE data acquisition.

Acquisition sequence:

1. Open the pre-designed `.lay64` layout.
2. Confirm the software reports `Hardware OK`.
3. Press `Acquire`.
4. Choose the `.DTA` data-storage file name.
5. Press `Start` to begin logging. `Test Active` indicates that `.DTA` logging
   has started.
6. With manual trigger enabled, press `Trigger Wave Stream` to create and start
   the `.WFS` waveform-streaming file.
7. At the end of the test, press `Stop/Abort`.
8. Confirm that one `.DTA` and one `.WFS` file were saved for the test.

### EasyAE Hardware Settings

The SOP screenshots show these settings for channel 1. Record any change in the
run log.

| Setting | Value |
| --- | --- |
| Threshold | Fixed, 31 dB |
| Preamplifier | Rxxa, passive, 26 dB |
| Analog filter | 5 to 100 kHz |
| Sample rate | 1 MS/s |
| PDT, HDT, HLT | 50, 200, 300 us |
| Maximum duration | 16 ms |
| Time-driven data interval | 10 ms |
| RMS/ASL time constant | 500 ms |
| Energy reference gain | 20 dB |
| Waveform streaming | Enabled, manual trigger, 1.024 ms pre-trigger |

The threshold and the maximum duration control the hit rate:

- Set the threshold above the background measured with flow and without boiling.
  At a lower threshold, noise is logged as hits before boiling. The hits then
  merge as boiling develops, and the hit rate decreases.
- With continuous boiling, a hit ends only at the maximum duration. A limit of
  16 ms and an HLT of 0.3 ms then give a constant rate near 61 hits per second.
- Storing a waveform with every hit on the USB AE Node also limits the hit rate.

Check the threshold and maximum duration in the exported hit file, because they
can differ from the test log. Use the ASL to compare boiling intensity.

### USB AE Node

Earlier tests, including the 2024 ramps in the dataset, used a MISTRAS 1283 USB AE
Node. It stores hit data, time-driven data, and short waveforms triggered by hits in
one `.DTA` file, and it cannot store a continuous waveform. The ASL is the RMS voltage in dB on both
units, but its level depends on the unit, filter, and sensor contact. Compare ASL
values only between tests with the same hardware and settings.

### Hit And Time Data Export

For hit-based and time-based ASCII outputs:

1. Navigate to `Post Analysis > ASCII Output > Line Display Setup > Select
   Messages to Display`.
2. Disable the other message categories and enable `Hit Data Display`.
3. Select the input `.DTA` file.
4. Save the output `.TXT` file using a descriptive name such as `Hit`.
5. Repeat the export with `Time Data Display` enabled to create the time-data
   `.TXT` file.

### Waveform Streaming Export

For waveform-streaming ASCII output:

1. Navigate to `Post Analysis > ASCII Output > Waveform Streaming ASCII Output`.
2. Select the `.WFS` file corresponding to the test.
3. Choose the folder where waveform CSV files will be written.
4. Select `Time of sample relative to trigger (T=0)` as the output time option.
5. Wait for EasyAE to finish generating all waveform CSV files.

`flowlab_ae.mistras.read_stream_csv` joins these files and stops if samples are
missing. The Python package [decode-wfs](https://pypi.org/project/decode-wfs/)
can read `.WFS` files without this export.

## Accelerometer Acquisition

Accelerometer data may be collected with PCB Piezotronics sensors through the
Raspberry Pi 4/MCC 172 IEPE workflow or through the LabVIEW accelerometer
workflow. Record the following metadata for each accelerometer file:

- Sensor model and mounting location.
- Sampling rate.
- Channel mapping.
- Units and sensitivity/calibration.
- Start/stop relationship to LabVIEW, EasyAE, and PSCS.
- Any anti-aliasing, filtering, or gain settings applied during acquisition.

## Clock Offsets

The instruments do not share a hardware trigger. Each file stores its own start
time, and the resolution limits the alignment:

| File | Start time | Resolution |
| --- | --- | --- |
| LabVIEW `.lvm` | Second (channel) header. The first header can hold the time at which the VI was opened | Below 1 ms |
| AEwin hit and time exports | Header | 1 s |
| PSCS log | `StartTime` | 1 s |
| `.cine` | Trigger time and number of the first frame | Below 1 ms |

The waveform stream starts after the `.DTA` file, when the stream is triggered.
Find this offset by matching hit arrival times.

## Synchronization Metadata

Each test should include a lightweight run log with:

- Test ID.
- Date and operator.
- Inlet temperature target.
- Flow-rate target.
- Heater power or voltage program.
- LabVIEW file name and logging start/stop notes.
- PSCS file name and sampling period.
- EasyAE `.DTA`, `.WFS`, hit-data, time-data, and waveform-output folder names.
- Accelerometer file name and sampling rate.
- Any observed disturbances, leaks, sensor remounting, or acoustic contact
  changes.

## Raw Data Preservation

Keep raw files unchanged. Write processed outputs to a separate folder and
record processing settings, including alignment method, time offsets, filters,
window lengths, and thresholds. For repository examples, prefer small,
representative, non-sensitive files.
