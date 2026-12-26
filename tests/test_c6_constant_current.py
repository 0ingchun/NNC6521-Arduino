import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/ESP32C6Bringup/pc'))
from constant_current import dc_plan
from protocol import validate_wave

class ConstantCurrentPlan(unittest.TestCase):
    def test_polarities_and_no_gaps(self):
        for ch in (1,2):
            for direction in ('正向','反向'):
                c,d,ua=dc_plan(ch,direction,'2.5')
                validate_wave(c,d)
                self.assertEqual((d,ua),([255],2500))
                self.assertEqual((c['positiveEnabled'],c['negativeEnabled']),
                                 (1,0) if direction=='正向' else (0,1))
                for key in ('asymmetric','restTicks','silentTicks','alternating','dischargeTicks','positiveOffset','negativeOffset'):
                    self.assertEqual(c[key],0)
    def test_invalid_current_is_not_silently_clipped(self):
        for v in ('0','0.999','100.001','nan','inf','abc','1.0001'):
            with self.subTest(v=v),self.assertRaises(ValueError):dc_plan(1,'正向',v)
        self.assertEqual(dc_plan(1,'正向','100')[2],100000)

if __name__=='__main__':unittest.main()
