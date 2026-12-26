import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/ESP32C6Bringup/pc'))
from manual_model import REGISTERS,REGISTER_KEYS,RECIPES,parse_script,field_value
from protocol import self_test_requests,preset,validate_wave

class ManualTests(unittest.TestCase):
    def test_generate_preserves_asymmetric_choice(self):
        for name in ('双相脉冲','正弦','三角','非对称'):
            config,data=preset(name,asymmetric=True)
            self.assertEqual(config['asymmetric'],1)
            self.assertEqual(len(data),128)
            validate_wave(config,data)
            if name!='非对称':self.assertEqual(data[:64],data[64:])
        self.assertEqual(preset('双相脉冲',True)[1][:64],[0]*32+[40]*32)
        with self.assertRaises(ValueError):preset('AM 包络',asymmetric=True)
        self.assertEqual(preset('双相脉冲')[0]['asymmetric'],0)

    def test_positive_only_discharge_zero(self):
        cfg,data=preset('双相脉冲')
        cfg.update(dischargePositive=1, dischargeTicks=0)
        with self.assertRaisesRegex(ValueError,'0x80'):validate_wave(cfg,data)
        validate_wave(dict(cfg,dischargeNegative=1),data)
        validate_wave(dict(cfg,dischargeTicks=1),data)

    def test_catalog_matches_driver_addresses(self):
        general={1,2,3,0x23,*range(0x30,0x3B),*range(0x40,0x49),0x52,0x53}
        wave={*range(14),*range(0x20,0x2F),0x31}
        expected={(0,a) for a in general}|{(1,a+b) for a in wave for b in (0,0x40)}
        self.assertEqual(REGISTER_KEYS,expected)
        for reg in REGISTERS:
            occupied=0
            for label,shift,width,maximum in reg['fields']:
                mask=((1<<width)-1)<<shift
                self.assertFalse(occupied&mask);occupied|=mask
                self.assertLessEqual(maximum,(1<<width)-1)
            self.assertLessEqual(occupied,255)
    def test_scripts_are_bounded_and_cannot_inject_commands(self):
        for script in RECIPES.values():
            for request in parse_script(script):request.encode(1)
        for bad in ['START 1 500','ARM 1','RAWARM 30000 1','WRITE 0 4 1','MASK 0 2 256 1','WAIT 10001','WAIT -1','READ 0 2\nEND','\n'.join(['WAIT 10000']*3),'READ 0 2\n'*201]:
            with self.assertRaises(ValueError,msg=bad):parse_script(bad)
        req=parse_script('EXPECT 0 0x02 0x03 # comment')[0]
        self.assertEqual(req.expect,{'value':3});self.assertEqual(req.args,(0,2))
    def test_fields_and_no_stimulus_self_test(self):
        pmu=next(r for r in REGISTERS if r['bank']==0 and r['address']==1)
        mask,value=field_value(pmu,{name:0 for name,_,_,_ in pmu['fields']})
        self.assertEqual(mask,0xF7);self.assertEqual(value,0)
        vals={name:0 for name,_,_,_ in pmu['fields']};vals['PMU使能']=2
        with self.assertRaises(ValueError):field_value(pmu,vals)
        self.assertFalse({'ARM','START','WRITE','RAWARM','MASK'}&{r.command for r in self_test_requests()})

if __name__=='__main__':unittest.main()
