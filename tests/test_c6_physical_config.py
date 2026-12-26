"""Inverse conversion tests; no serial connection or output."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/ESP32C6Bringup/pc'))
from physical_config import convert_physical
from protocol import preset, validate_wave
from wave_timing import calculate_timing


def request(**changes):
    result=dict(time_mode='phase',positive_us=200,negative_us=200,rest_us=10,phase_us=0,
                repetition_mode='frequency',repetition=100)
    result.update(changes);return result


class PhysicalTests(unittest.TestCase):
    def test_default_roundtrip_does_not_change_amplitude_or_inputs(self):
        c,data=preset('双相脉冲');before=copy.deepcopy((c,data))
        new,points,report=convert_physical(c,data,2000000,0,request())
        self.assertEqual((new,points),before);self.assertEqual((c,data),before)
        self.assertIn('100 Hz',report)

    def test_half_duration_point_interval_and_frequency(self):
        c,data=preset('非对称')
        req=request(positive_us=500,negative_us=1000,rest_us=20,repetition=200)
        new,points,report=convert_physical(c,data,2000000,0,req)
        # 64 points impose a 32us quantum on a complete half.
        self.assertEqual((new['positiveTicks'],new['negativeTicks']),(16,31))
        t=calculate_timing(new,len(points),2000000,0)
        self.assertEqual((t['positive_us'],t['negative_us'],t['period_us']),(512,992,5000))
        self.assertIn('+12 µs',report)
        new,_,_=convert_physical(c,data,2000000,1,request(time_mode='point',positive_us=2,negative_us=3))
        self.assertEqual((new['positiveTicks'],new['negativeTicks']),(2,3))

    def test_common_current_selects_gain_and_preserves_shape(self):
        c,_=preset('双相脉冲');data=[0,20,40]
        new,points,report=convert_physical(c,data,2000000,0,request(amplitude_ua=[10000]))
        self.assertEqual(new['gain'],2);self.assertEqual(points,[0,98,196])
        self.assertAlmostEqual(points[-1]*25.5*new['gain'],9996)
        self.assertIn('-4 µA',report)

    def test_asymmetric_independent_peaks_share_gain(self):
        c,data=preset('非对称')
        new,points,_=convert_physical(c,data,2000000,0,request(amplitude_ua=[1000,10000]))
        self.assertEqual(new['gain'],2);self.assertEqual((max(points[:64]),max(points[64:])),(20,196))
        self.assertEqual(points[:4],[0]*4);validate_wave(new,points)

    def test_peak_at_cap_quantizes_down_and_never_exceeds_cap(self):
        c,data=preset('双相脉冲');c['maxCurrentMicroamps']=1000
        new,points,_=convert_physical(c,data,2000000,0,request(amplitude_ua=[1000]))
        self.assertEqual(max(points),39);validate_wave(new,points)
        c['maxCurrentMicroamps']=100000
        new,points,_=convert_physical(c,data,2000000,0,request(amplitude_ua=[100000]))
        self.assertEqual(new['gain'],16);self.assertEqual(max(points)*25.5*16,99960)

    def test_scaling_explicitly_resets_offsets_and_can_repair_amplitude(self):
        c,data=preset('双相脉冲');c.update(positiveOffset=255,negativeShift=1)
        new,_,_=convert_physical(c,data,2000000,0,request(amplitude_ua=[1000]))
        for key in ('positiveOffset','negativeOffset','positiveShift','negativeShift'):self.assertEqual(new[key],0)
        with self.assertRaises(ValueError):convert_physical(c,data,2000000,0,request())

    def test_infeasible_period_boundaries_and_nonfinite_are_rejected(self):
        c,data=preset('双相脉冲')
        for req in (request(repetition=100000),request(positive_us=.1),request(rest_us=-1),
                    request(positive_us=float('nan')),request(repetition=float('inf')),
                    request(repetition_mode='silent',repetition=100000000),request(amplitude_ua=[100001])):
            with self.assertRaises(ValueError):convert_physical(c,data,2000000,0,req)
        new,_,_=convert_physical(c,data,2000000,0,request(repetition_mode='period',repetition=410))
        self.assertEqual(new['silentTicks'],0)

    def test_zero_shape_and_zero_current(self):
        c,_=preset('双相脉冲')
        with self.assertRaises(ValueError):convert_physical(c,[0,0],2000000,0,request(amplitude_ua=[1000]))
        new,data,_=convert_physical(c,[0,0],2000000,0,request(amplitude_ua=[0]))
        self.assertEqual(data,[0,0]);validate_wave(new,data)

    def test_am_only_accepts_direct_silent_with_raw_period_conversion(self):
        c,data=preset('AM 包络')
        with self.assertRaises(ValueError):convert_physical(c,data,2000000,0,request())
        new,_,_=convert_physical(c,data,2000000,0,request(repetition_mode='silent',repetition=1000,
                                                       alternating_us=5,alternating_silent_us=2))
        self.assertEqual((new['alternatingPeriodTicks'],new['alternatingSilentTicks']),(10,4))
        c,data=preset('双相脉冲');c['dischargePositive']=1
        with self.assertRaises(ValueError):convert_physical(c,data,2000000,0,request())


if __name__=='__main__':unittest.main()
