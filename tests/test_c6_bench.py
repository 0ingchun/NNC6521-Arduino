import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples/ESP32C6Bringup/pc'))
from bench_test import cases
from protocol import validate_wave


class BenchPlanTests(unittest.TestCase):
    def test_loaded_channel_routes_outputs_but_preserves_detection_channels(self):
        self.assertTrue(all(c['start']==2 for c in cases('current',2)))
        self.assertEqual(cases('detection',1), cases('detection',2))
        self.assertEqual([c['start'] for c in cases('waves',2)][-2:],[3,4])
        with self.assertRaises(ValueError):cases('current',3)

    def test_all_output_plans_are_valid_and_bounded(self):
        for suite in ('current', 'waves', 'detection', 'interrupts'):
            for case in cases(suite):
                with self.subTest(case=case['name']):
                    plan = case['plan']
                    validate_wave(plan['config'], plan['samples'])
                    self.assertLessEqual(plan['duration_ms'], 8000)
                    self.assertNotIn('nominal_current_ma', plan)

    def test_both_irq_addresses_are_reachable(self):
        for case in cases('interrupts'):
            first, second = case['wirq'][2:4]
            self.assertNotEqual(first, second)
            self.assertTrue(0 <= first < len(case['plan']['samples']))
            self.assertTrue(0 <= second < len(case['plan']['samples']))


if __name__ == '__main__':
    unittest.main()
