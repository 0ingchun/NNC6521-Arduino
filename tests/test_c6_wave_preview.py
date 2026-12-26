"""Discrete samples and assumed AM display; does not validate hardware timing."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/ESP32C6Bringup/pc'))
from protocol import preset
from wave_preview import preview_records,carrier_segments


class PreviewTests(unittest.TestCase):
    def test_single_point_is_held_each_phase_and_rest_is_separate(self):
        c,_=preset('双相脉冲');c.update(positiveTicks=500,negativeTicks=500)
        records,t=preview_records(c,[98],2000000,0)
        self.assertEqual(len(records),2)
        self.assertEqual([(r['start_us'],r['end_us'],r['current_ua']) for r in records],[(0,250,2499),(260,510,-2499)])
    def test_asymmetric_addresses_and_effective_amplitudes(self):
        c,d=preset('非对称');c.update(positiveShift=1,positiveOffset=3,gain=2)
        records,_=preview_records(c,d,2000000,1)
        self.assertEqual([r['address'] for r in records],list(range(128)))
        self.assertEqual(records[4]['effective'],23);self.assertEqual(records[4]['current_ua'],1173)
        self.assertEqual(records[64]['start_us'],64*4+20)
        self.assertEqual(records[-1]['end_us']-records[-1]['start_us'],8)
    def test_am_sign_gap_and_phase_continuity_across_samples(self):
        records=[dict(start_us=0,end_us=75,current_ua=100),dict(start_us=75,end_us=200,current_ua=200)]
        segments=carrier_segments(records,0,200,100,10)
        self.assertEqual(segments,[(0,40,100),(40,50,0),(50,75,-100),(75,90,-200),(90,100,0),
                                   (100,140,200),(140,150,0),(150,190,-200),(190,200,0)])
    def test_carrier_view_can_start_mid_cycle(self):
        records=[dict(start_us=0,end_us=1000,current_ua=100)]
        self.assertEqual(carrier_segments(records,60,110,100,0),[(60,100,-100),(100,110,100)])
    def test_ambiguous_large_gap_and_dense_events_are_not_faked(self):
        records=[dict(start_us=0,end_us=100000000,current_ua=100)]
        with self.assertRaisesRegex(ValueError,'间隔'):carrier_segments(records,0,100,100,50)
        with self.assertRaisesRegex(ValueError,'过密'):carrier_segments(records,0,100000000,1,0)
    def test_disabled_phase_and_clock_divider(self):
        c,d=preset('双相脉冲');c['positiveEnabled']=0
        records,_=preview_records(c,d,1000000,1)
        self.assertEqual(len(records),2);self.assertEqual(records[0]['start_us'],40)
        self.assertEqual(records[1]['end_us'],840)

if __name__=='__main__':unittest.main()
