import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/ESP32C6Bringup/pc'))
from protocol import preset, validate_wave
from wave_editor import sample_limits


class EditorLimits(unittest.TestCase):
    def test_limits_match_validator_at_every_raw_code(self):
        config,_=preset('双相脉冲')
        for gain in (1,2,4,8,16):
            for shift in (0,1,4,8):
                for offset in (0,3,100):
                    c=dict(config,gain=gain,positiveShift=shift,positiveOffset=offset,maxCurrentMicroamps=5000)
                    valid=[]
                    for code in range(256):
                        try:validate_wave(c,[code]);valid.append(code)
                        except ValueError:pass
                    if valid:self.assertEqual(sample_limits(c,1),[max(valid)])
                    else:
                        with self.assertRaises(ValueError):sample_limits(c,1)
    def test_shift_bin_and_disabled_phase(self):
        c,_=preset('双相脉冲')
        c.update(maxCurrentMicroamps=255,positiveShift=2,positiveOffset=3,negativeEnabled=0)
        self.assertEqual(sample_limits(c,1),[31])
        c['asymmetric']=1
        self.assertEqual(sample_limits(c,128),[31]*64+[255]*64)


if __name__=='__main__':unittest.main()
