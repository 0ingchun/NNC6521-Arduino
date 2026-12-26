"""Physical feature generation: nominal arithmetic, not hardware validation."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/ESP32C6Bringup/pc'))
from protocol import preset,validate_wave
from wave_features import FIELDS,NAMES,generate_features
from wave_timing import calculate_timing


def defaults(name):
    return {key:value*(1000 if unit=='mA' else 1) for key,_,value,unit in FIELDS[name]}


class FeaturesTests(unittest.TestCase):
    def setUp(self):self.base,_=preset('双相脉冲')
    def make(self,name,**kwargs):
        params=defaults(name);params.update(kwargs)
        return generate_features(self.base,2000000,0,name,params)

    def test_all_templates_and_input_immutability(self):
        before=copy.deepcopy(self.base)
        for name in NAMES:
            with self.subTest(name=name):
                c,d,report=self.make(name);validate_wave(c,d)
                self.assertTrue(report);self.assertEqual(c['maxCurrentMicroamps'],self.base['maxCurrentMicroamps'])
                self.assertEqual(c['dischargePositive'],0);self.assertEqual(c['dischargeNegative'],0)
        self.assertEqual(self.base,before)

    def test_pulse_width_has_no_hidden_zero_sample(self):
        c,d,_=self.make('双相脉冲',positive=100,negative=300,peak=10000)
        t=calculate_timing(c,len(d),2000000,0)
        self.assertEqual(d,[196]);self.assertEqual(c['gain'],2)
        self.assertEqual((t['positive_us'],t['negative_us'],t['period_us']),(100,300,10000))

    def test_sine_has_full_period_and_zero_gaps(self):
        c,d,report=self.make('正弦',frequency=100,count=128)
        self.assertEqual((c['positiveTicks'],c['negativeTicks'],c['silentTicks'],c['restTicks']),(78,78,0,0))
        self.assertEqual(len(d),128);self.assertEqual(d[0],0);self.assertEqual(max(d),d[64])
        t=calculate_timing(c,len(d),2000000,0)
        self.assertAlmostEqual(t['frequency_hz'],1000000/9984)
        self.assertIn('完整正弦频率',report)

    def test_triangle_joint_ramp_quantization_and_period(self):
        c,d,report=self.make('三角',rise=100,fall=300,count=80,frequency=1000)
        self.assertEqual(c['positiveTicks'],10);self.assertEqual(len(d),80)
        self.assertEqual(d.index(max(d)),20)
        self.assertIn('目标 100 µs → 100 µs',report);self.assertIn('目标 300 µs → 300 µs',report)
        self.assertEqual(c['silentTicks'],400)

    def test_asymmetric_shapes_independent_peaks_and_lengths(self):
        c,d,_=self.make('非对称',positive=320,negative=640,positive_peak=1000,negative_peak=10000,
                        positive_shape='半正弦',negative_shape='矩形')
        self.assertEqual(c['asymmetric'],1);self.assertEqual(len(d),128)
        self.assertEqual((c['positiveTicks'],c['negativeTicks']),(10,20))
        self.assertEqual(d[0],0);self.assertEqual(max(d[:64]),20);self.assertEqual(d[64:],[196]*64)

    def test_am_modulation_extremes_and_carrier_setting(self):
        for depth in (0,50,100):
            with self.subTest(depth=depth):
                c,d,report=self.make('AM 包络',depth=depth,carrier=20000,envelope=200,count=100,peak=10000)
                self.assertEqual((c['positiveEnabled'],c['negativeEnabled'],c['alternating']),(1,0,1))
                self.assertEqual(c['alternatingPeriodTicks'],100);self.assertEqual(c['positiveTicks'],100)
                if depth==0:self.assertEqual(min(d),max(d))
                if depth==100:self.assertEqual(min(d),0)
                if depth==50:self.assertAlmostEqual(100*(max(d)-min(d))/(max(d)+min(d)),50,delta=1)
                self.assertIn('待实测',report);self.assertIn('手册名义',report)

    def test_invalid_targets_reject_without_clamping(self):
        cases=[('双相脉冲',dict(frequency=1000000)),('正弦',dict(frequency=0)),
               ('三角',dict(rise=0)),('三角',dict(fall=float('nan'))),('非对称',dict(positive_peak=100001)),
               ('AM 包络',dict(depth=101)),('AM 包络',dict(carrier=10000000)),('正弦',dict(count=3)),
               ('正弦',dict(count=4.5)),('AM 包络',dict(silent=-1))]
        for name,params in cases:
            with self.subTest(name=name,params=params):
                with self.assertRaises(ValueError):self.make(name,**params)

    def test_clock_divider_is_used_and_never_changed(self):
        params=defaults('双相脉冲')
        c,_,_=generate_features(self.base,1000000,2,'双相脉冲',params)
        self.assertEqual(c['positiveTicks'],50);self.assertEqual(c['restTicks'],3)


if __name__=='__main__':unittest.main()
