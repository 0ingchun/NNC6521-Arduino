"""Offline lead-off conversion and dynamic command planning tests."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples/ESP32C6Bringup/pc'))
from lead_settings import calculate, peak_ua, settings_checked, threshold_ua
from protocol import LEAD_FIELDS, defaults, preset


class LeadCalculation(unittest.TestCase):
    def setUp(self):
        self.lead = defaults(LEAD_FIELDS)
        self.lead['mask'] = 3
        c, _ = preset('双相脉冲')
        self.waves = {1: (dict(c), [0, 196]), 2: (dict(c), [0, 98])}

    def test_known_voltage_inverse_resistance_and_unknown_calibration(self):
        self.assertEqual(threshold_ua(2, 1, None), None)
        self.assertAlmostEqual(threshold_ua(2, 1, 4.5), 500)
        self.assertAlmostEqual(threshold_ua(2, 33, 4.5), 500/33)
        self.assertAlmostEqual(threshold_ua(2, 1, 4.5, 9), 1000)

    def test_manual_preserves_register_values_and_inputs(self):
        before = copy.deepcopy(self.lead)
        cfg, currents, peaks = calculate(self.lead, {}, {})
        self.assertEqual(cfg, before); self.assertEqual(self.lead, before)
        self.assertEqual(currents, {1: None, 2: None}); self.assertEqual(peaks, {})

    def test_dynamic_digital_shared_policy_and_channel_mask(self):
        for policy, expected in [('max',159), ('min',79), ('ch1',159), ('ch2',79)]:
            cfg, _, _ = calculate(self.lead, dict(dynamic=True, shared=policy), self.waves)
            self.assertEqual(cfg['threshold'], expected)
            self.assertEqual((cfg['vdac1'], cfg['vdac2']), (2, 2))
        cfg, _, peaks = calculate(self.lead, dict(dynamic=True), self.waves, 2)
        self.assertEqual((cfg['mask'], cfg['threshold']), (2, 79))
        self.assertEqual(set(peaks), {2})

    def test_dynamic_analog_rounding_uses_each_sr_and_calibration(self):
        settings = dict(dynamic=True, track_vdac=True, ratio=20, sr1=1, sr2=33, lsb1=1, lsb2=1)
        cfg, estimates, _ = calculate(self.lead, settings, self.waves)
        self.assertEqual((cfg['vdac1'],cfg['vdac2']), (18,297))
        self.assertAlmostEqual(estimates[1], 1000)
        self.assertAlmostEqual(estimates[2], 500)

    def test_dynamic_uses_factory_model_peak_when_available(self):
        cfg, _, peaks = calculate(self.lead, dict(dynamic=True), self.waves,
                                  calibrated_peaks={1: 6000})
        self.assertEqual(peaks[1], 6000)
        self.assertEqual(peaks[2], 2499)
        self.assertEqual(cfg['threshold'], 79)

    def test_peak_respects_asymmetry_disabled_phase_shift_offset_and_gain(self):
        c, _ = preset('非对称')
        c.update(gain=2, positiveShift=1, positiveOffset=3, negativeShift=2, negativeOffset=1)
        wave = (c, [40]*64 + [200]*64)
        self.assertEqual(peak_ua(wave), 51*2*25.5)
        c['negativeEnabled']=0
        self.assertEqual(peak_ua(wave), 23*2*25.5)

    def test_invalid_dynamic_inputs_never_silently_clip(self):
        for change in ({}, dict(lsb1=0.000001, lsb2=1), dict(lsb1=1e6, lsb2=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                calculate(self.lead, dict(dynamic=True, track_vdac=True, **change), self.waves)
        for mask,waves in [(0,self.waves),(3,{}),(3,{1:(self.waves[1][0],[0]),2:self.waves[2]})]:
            with self.assertRaises(ValueError):
                calculate(dict(self.lead,mask=mask), dict(dynamic=True), waves)
        with self.assertRaises(ValueError):
            calculate(self.lead, dict(dynamic=True, shared='ch1'), self.waves, 2)

    def test_sub_lsb_digital_threshold_is_rejected(self):
        with self.assertRaises(ValueError):
            calculate(dict(self.lead,mask=1), dict(dynamic=True), {1:(dict(self.waves[1][0],positiveShift=8,positiveOffset=0,negativeShift=8),[1])})

    def test_settings_reject_nonfinite_negative_and_bad_types(self):
        for change in [dict(sr1=0),dict(sr2=-1),dict(lsb1=float('nan')),dict(offset2=float('inf')),
                       dict(ratio=100),dict(dynamic='true'),dict(sr1=True),dict(shared='invalid')]:
            with self.subTest(change=change), self.assertRaises(ValueError): settings_checked(change)


if __name__ == '__main__': unittest.main()
