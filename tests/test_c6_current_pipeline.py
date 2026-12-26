import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/ESP32C6Bringup/pc'))
from protocol import defaults,WAVE_FIELDS
from current_pipeline import *
from wave_preview import preview_records

class CurrentPipelineTests(unittest.TestCase):
    def test_factory_upload_does_not_apply_nominal_ceiling_to_shape(self):
        c=defaults(WAVE_FIELDS);c.update(gain=16,maxCurrentMicroamps=60000)
        jobs=requests_for_current(2,c,[255],FACTORY,60000)
        self.assertEqual(jobs[-1],Request('CALAPPLY',(2,1,60000)))
        self.assertFalse(any(x.command in ('START','ARM','DCSTART','END') for x in jobs))
        with self.assertRaises(ValueError):requests_for_current(2,c,[255],RAW)
    def test_explicit_compatibility_and_clipping(self):
        c=defaults(WAVE_FIELDS)
        self.assertEqual(requests_for_current(1,c,[255],COMPAT,100000,True)[-1].args,(1,1,100000,1,1))
        text=response_description(dict(samples=[255],gain=16,coefficient_na=20000,source=3,peak_ua=100000,clipped=True,modeled_peak_na=81600000))
        self.assertIn('默认系数',text);self.assertIn('81600',text);self.assertIn('未达到目标',text)
    def test_physical_preview_uses_returned_coefficient(self):
        c=defaults(WAVE_FIELDS);c.update(gain=16,maxCurrentMicroamps=100000)
        records,_=preview_records(c,[255],2000000,0,24000)
        self.assertEqual(records[0]['current_ua'],97920)
        self.assertEqual(records[1]['current_ua'],-97920)
        with self.assertRaises(ValueError):preview_records(c,[255],2000000,0)
    def test_invalid_request_never_creates_upload(self):
        c=defaults(WAVE_FIELDS)
        for peak in ('nan','inf','1.1',999,100001):
            with self.assertRaises(ValueError):requests_for_current(1,c,[255],FACTORY,peak)
        c['positiveOffset']=1
        with self.assertRaises(ValueError):requests_for_current(1,c,[255],FACTORY,5000)
