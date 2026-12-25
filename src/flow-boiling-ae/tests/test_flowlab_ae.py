"""Tests with synthetic signals and small files. Run with: python -m unittest discover -s tests"""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flowlab_ae import hits, images, loop, mistras, onset, power, ramps, thermal

HITS_USB = """C:\\FL-1.DTA
MISTRAS-2001 (r) Location Version

Tue May 28 13:09:21 2024

 ID     SSSSSSSS.mmmuuun      PARA1  CH  RISE  COUN  ENER  DURATION AMP A-FRQ    RMS ASL PCNTS THR R-FRQ I-FRQ SIG STRNGTH  ABS-ENERGY
  1        7.7816862     0.1221   1   328    20    20      2304  47     8 0.0020  29     7  40     7    21 126.438E+03   1.340E+03
  1       21.0758815     0.1221   1   900    13    36      3181  50     4 0.0022  30     5  40     4     5 231.037E+03   2.812E+03
"""
HITS_EASY = """FL-2.DTA

Mon Apr 14 12:36:50 2025

 ID     SSSSSSSS.mmmuuun      PARA1  CH  RISE  COUN  ENER  DURATION A-FRQ    RMS PCNTS THR R-FRQ I-FRQ SIG STRNGTH  ABS-ENERGY FRQ-C P-FRQ   AMP   ASL
  1            0.0000170     0.0172   1  1743    10     2      2721     4 0.0002     7  21     3     4  17.968E+03  24.751E+00   139     2  28.5  23.4
"""
TIME_EASY = """Mon Apr 14 12:36:50 2025

 ID     SSSSSSSS.mmmuuun      PARA1
  2            0.0100355     0.0174
  CH:[    RMS THR  ABS-ENERGY   ASL]
   1:[ 0.0000  21   0.000E+00   0.1]
  2            0.0200355     0.0169
  CH:[    RMS THR  ABS-ENERGY   ASL]
   1:[ 0.0002  21   3.000E+00  23.4]
"""


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def file(self, name, content):
        p = Path(self.tmp.name) / name
        p.write_bytes(content) if isinstance(content, bytes) else p.write_text(content)
        return p

    def test_hit_exports_with_different_column_orders(self):
        a, b = mistras.read_hits(self.file("a.TXT", HITS_USB)), mistras.read_hits(self.file("b.TXT", HITS_EASY))
        self.assertEqual(a.AMP.tolist(), [47, 50])
        self.assertEqual(a.ASL.tolist(), [29, 30])
        self.assertEqual((b.AMP[0], b.ASL[0], b.DURATION[0]), (28.5, 23.4, 2721))
        self.assertEqual(mistras.read_start_time(self.file("c.TXT", HITS_USB)).hour, 13)

    def test_time_data_export(self):
        d = mistras.read_time_data(self.file("t.TXT", TIME_EASY))
        self.assertEqual(d.ASL.tolist(), [0.1, 23.4])
        self.assertEqual(d.TIME.tolist(), [0.0100355, 0.0200355])

    def test_dta_messages(self):
        def message(ident, seconds, rest=b""):
            body = int(seconds / mistras.TOT_TICK_S).to_bytes(6, "little") + rest
            return struct.pack("<HB", len(body) + 1, ident) + body
        wave = np.arange(-8, 8, dtype="<i2")
        r = mistras.read_dta(self.file("x.DTA", message(1, .5) + message(173, 0, b"abc" + wave.tobytes()) + message(2, 1, bytes([0, 0, 31]))), 16)
        self.assertEqual((r["hit_time"][0], r["waveform_time"][0], r["time_data"].ASL[0]), (.5, .5, 31))
        np.testing.assert_array_equal(r["waveform"][0], wave)
        r = mistras.read_dta(Path(self.tmp.name) / "x.DTA", None)
        self.assertEqual((len(r["hit_time"]), len(r["waveform"])), (1, 0))

    def stream(self, first, n):
        t = "\n".join(f"{(first + i) / 1e6 - .001:.6f},{(i % 5) * mistras.STREAM_LSB_V:.8f}" for i in range(n))
        self.file(f"STREAM1_1_{first}_{first + n - 1}.csv", "header\n" * 12 + t + "\n")

    def test_stream_is_joined_and_gaps_are_reported(self):
        self.stream(0, 100), self.stream(100, 60)
        x, t0 = mistras.read_stream_csv(self.tmp.name, workers=1)
        self.assertEqual((len(x), t0, x[4], x[104]), (160, -.001, 4, 4))
        self.stream(200, 10)
        with self.assertRaises(ValueError):
            mistras.read_stream_csv(self.tmp.name, workers=1)

    def test_psu_log(self):
        s, t, p = loop.read_psu(self.file("p.csv", "FileType:PSCS_Data_Log\nStartTime:Jul 22, 2024 2:22:17 PM\nSampling:2S\nRec:0,20000,1700\nRec:1,48000,3750\n"))
        self.assertEqual((s.hour, t.tolist()), (14, [0, 2]))
        np.testing.assert_allclose(p, [34, 180])

    def test_lvm_uses_channel_start_time(self):
        head = "LabVIEW Measurement\nDate\t2024/07/22\nTime\t10:44:24.96\n***End_of_Header***\nDate\t2024/07/22\t2024/07/22\nTime\t14:22:41.2206599999\t14:22:41.2206599999\n***End_of_Header***\n"
        names = "X_Value\tTest Section Heater (Filtered)\tInline Heater (Filtered)\tPressure Drop\tInlet Temperature\tOutlet Temperature\tFlow Rate Sensor\tComment\n"
        s, d = loop.read_lvm(self.file("a.lvm", head + names + "0.0\t102\t97\t.3\t95\t96\t.1\n0.1\t103\t97\t.3\t95\t96\t4.9\n0.2\t10"))
        self.assertEqual((s.hour, s.microsecond, len(d)), (14, 220659, 2))
        self.assertEqual((d.T_heater[1], d.T_in[1], d.T_out[1], d.V_flow[1]), (103, 95, 96, 4.9))


class Signals(unittest.TestCase):
    def pulses(self, starts, width=50, n=200000):
        x = np.zeros(n)
        for s in starts:
            x[s:s + width] = hits.threshold_volts(60)
        return x

    def test_quiet_gap_separates_hits(self):
        h = hits.detect_hits(self.pulses([1000, 1200, 5000]), 40, 200, 300, 1e6)   # 1200 is within the HDT of 1000
        self.assertEqual(h[:, 0].tolist(), [1000, 5000])
        self.assertEqual(h[:, 1].tolist(), [249, 49])

    def test_lockout_hides_a_crossing(self):
        h = hits.detect_hits(self.pulses([1000, 1400]), 40, 200, 300, 1e6)
        self.assertEqual(len(h), 1)

    def test_continuous_signal_gives_a_rate_set_by_the_maximum_duration(self):
        x = np.full(1_000_000, hits.threshold_volts(60))
        h = hits.detect_hits(x, 40, 200, 300, 16000)
        np.testing.assert_allclose(np.diff(h[:, 0]), 16300, atol=2)

    def test_minimum_interval_limits_the_rate(self):
        h = hits.detect_hits(self.pulses(range(0, 200000, 1000)), 40, 200, 300, 1e6, min_interval_us=4400)
        self.assertGreaterEqual(np.diff(h[:, 0]).min(), 4400)

    def test_level_and_rate(self):
        self.assertEqual(len(hits.detect_hits(np.zeros(10), 40, 200, 300, 1e6)), 0)
        self.assertAlmostEqual(hits.signal_level_db(np.full(100, hits.threshold_volts(35))), 35)
        self.assertEqual(hits.hit_rate([.1, .2, 1.5, 9], 3).tolist(), [2, 1, 0])

    def test_band_level_of_a_sine(self):
        t = np.arange(7168) / 1e6
        b = hits.band_levels(10 * np.sin(2 * np.pi * 31250 * t), [(10, 20), (25, 40)])
        self.assertAlmostEqual(b[1], 10 * np.log10(50), delta=.1)
        self.assertLess(b[0], b[1] - 40)


class Reduction(unittest.TestCase):
    def test_flow_rate_from_pulses(self):
        t = np.arange(0, 30, .0005)
        v = np.where((t * 1e6 % 5454.545) < 2727, 5.0, 0.0)     # 183.33 pulses/s is 500 mL/min
        np.testing.assert_allclose(loop.flow_rate(t, v, [10, 15]), 500, rtol=.002)

    def test_energy_balance(self):
        self.assertAlmostEqual(float(thermal.heat_loss(124.695)), 3.44)
        a, t0 = thermal.fit_heat_loss([30, 60, 90], [.2, 1.4, 2.6])
        self.assertAlmostEqual(a, .04), self.assertAlmostEqual(t0, 25)
        q = float(thermal.mass_flow(500)) * thermal.CP * 4
        self.assertAlmostEqual(float(thermal.equilibrium_quality(q, 0, 500, 95)), 0)
        self.assertAlmostEqual(float(thermal.temperature_rise(q + 3, 3, 500)), 4)

    def test_onset_needs_consecutive_steps(self):
        self.assertEqual(onset.step_onset([10, 20, 30, 40, 50, 60], [0, 5, 0, 5, 5, 5], 1), 40)
        self.assertTrue(np.isnan(onset.step_onset([10, 20, 30], [0, 0, 0], 1)))
        v = np.r_[np.zeros(30), 5, np.zeros(10), np.full(40, 5.)]
        self.assertEqual(onset.time_onset(v, 0, 3, share=1), 41)

    def test_power_steps_average_the_end_of_each_step(self):
        d = pd.DataFrame(dict(t=np.arange(120), power=np.repeat([30., 60.], 60), rising=True, asl=np.r_[np.zeros(60), np.zeros(30), np.full(30, 7.)],
                              hits=2, T_heater=100, T_in=95, T_out=96, flow=500))
        s = ramps.power_steps(d)
        self.assertEqual((s.power.tolist(), s.asl.tolist(), s.hit_rate.tolist()), ([30, 60], [0, 7], [2, 2]))

    def test_moving_pixel_fraction(self):
        rng = np.random.default_rng(0)
        f = 300 + rng.normal(0, 3, (8, 40, 60))
        f[::2, :, 30:] += 60
        self.assertAlmostEqual(images.moving_pixel_fraction(images.burst_std(f)), 50, delta=1)

    def test_active_channel_length(self):
        rows = 150 + 11.45 * np.arange(28)
        s = np.zeros((3, 512, 512))
        for y in rows + 2:
            s[:, int(y) - 2:int(y) + 3, 240:] = 30
        found = images.channel_rows(s)
        self.assertLess(np.abs(found - rows - 2).max(), 1.5)
        self.assertAlmostEqual(images.active_channel_length(s[0], found), 50, delta=5)

    def test_left_out_ramp_is_not_used_in_the_fit(self):
        from sklearn.linear_model import LinearRegression
        w = pd.DataFrame(dict(run=list("aaabbb"), asl=[1., 2, 3, 1, 2, 3], power=[10., 20, 30, 15, 25, 35]))
        np.testing.assert_allclose(power.leave_one_ramp_out(w, ["asl"], LinearRegression), [15, 25, 35, 10, 20, 30])


if __name__ == "__main__":
    unittest.main()
