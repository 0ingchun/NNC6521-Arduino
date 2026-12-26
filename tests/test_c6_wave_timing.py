"""Timing arithmetic from A/3 Figure 6-3; no serial or hardware required."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples/ESP32C6Bringup/pc'))
from protocol import preset
from wave_timing import calculate_timing, describe_timing, format_time


class TimingTests(unittest.TestCase):
    def test_default_two_points_are_two_intervals_not_one(self):
        c, samples = preset('双相脉冲')
        t = calculate_timing(c, len(samples), 2000000, 0)
        self.assertEqual(t['tick_us'], .5)
        self.assertEqual((t['positive_us'], t['negative_us'], t['rest_us'], t['silent_us']), (200, 200, 10, 9590))
        self.assertEqual((t['period_us'], t['frequency_hz']), (10000, 100))
        self.assertFalse(t['reference_only'])

    def test_asymmetric_uses_64_points_per_half(self):
        c, samples = preset('非对称')
        t = calculate_timing(c, len(samples), 2000000, 0)
        self.assertEqual((t['positive_us'], t['negative_us']), (128, 256))
        with self.assertRaises(ValueError): calculate_timing(c, 64, 2000000, 0)

    def test_division_and_external_clock_scale_every_segment(self):
        c, samples = preset('双相脉冲');c['phaseDelayTicks'] = 20
        for divider in range(8):
            t = calculate_timing(c, len(samples), 3000000, divider)
            self.assertAlmostEqual(t['period_us'], 20000 * 1000000 * 2**divider / 3000000)
            self.assertAlmostEqual(t['phase_us'], 20 * 1000000 * 2**divider / 3000000)
            self.assertAlmostEqual(t['frequency_hz'], 150 / 2**divider)

    def test_single_phase_zero_gaps_and_phase_delay_not_in_period(self):
        c, _ = preset('双相脉冲')
        c.update(negativeEnabled=0, restTicks=0, silentTicks=0, phaseDelayTicks=60000)
        t = calculate_timing(c, 1, 2000000, 0)
        self.assertEqual((t['period_us'], t['negative_us'], t['frequency_hz']), (100, 0, 10000))
        self.assertTrue(t['reference_only'])

    def test_am_and_discharge_uncertainty_is_explicit(self):
        c, samples = preset('AM 包络');t = calculate_timing(c, len(samples), 2000000, 0)
        self.assertEqual((t['positive_us'], t['alternating_us'], t['alternating_silent_us']), (8000, 100, 10))
        self.assertTrue(t['reference_only'])
        text = describe_timing(c, t, 2000000, 0, 500)
        self.assertIn('载波实际频率待实测', text)
        c, samples = preset('双相脉冲');c.update(dischargePositive=1, dischargeTicks=63)
        t = calculate_timing(c, len(samples), 2000000, 0)
        self.assertEqual(t['period_us'], 10000)
        self.assertIn('未计入', describe_timing(c, t, 2000000, 0, 500))

    def test_discharge_estimate_does_not_change_programmed_ticks(self):
        c, samples = preset('双相脉冲')
        for pos, neg, extra in [(1,0,7),(0,1,71),(1,1,142)]:
            c.update(dischargeTicks=7,dischargePositive=pos,dischargeNegative=neg)
            timing = calculate_timing(c,len(samples),2000000,0)
            self.assertEqual(timing['period_us'],10000)
            self.assertIn(f'约 {extra} ticks',describe_timing(c,timing,2000000,0,500))

    def test_bounds_and_time_units(self):
        c, _ = preset('双相脉冲')
        for count, source, divider in [(0,2000000,0),(129,2000000,0),(2,0,0),(2,2000000,8)]:
            with self.assertRaises(ValueError): calculate_timing(c,count,source,divider)
        c.update(positiveTicks=65535, negativeTicks=65535, restTicks=65535, silentTicks=0xFFFFFF)
        t = calculate_timing(c,128,1,7)
        self.assertGreater(t['period_us'], 0);self.assertGreater(t['frequency_hz'], 0)
        self.assertEqual([format_time(x) for x in (.5,200,10000,1000000)], ['0.5 µs','200 µs','10 ms','1 s'])


if __name__ == '__main__': unittest.main()
