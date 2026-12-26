import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/ESP32C6Bringup/pc'))
from protocol import defaults,WAVE_FIELDS,BEGIN_FIELDS
from physical_config import convert_physical
from wave_features import generate_features
from clock_planner import choose_clock,preparation,retime

class ClockPlannerTests(unittest.TestCase):
    def setUp(self):self.cfg=defaults(WAVE_FIELDS)
    def request(self,**kwargs):
        return dict(dict(time_mode='phase',positive_us=100000,negative_us=100000,rest_us=0,phase_us=0,repetition_mode='frequency',repetition=4),**kwargs)
    def test_select_minimum_suitable_divider_and_preserve_peer_time(self):
        p=choose_clock(lambda d:convert_physical(self.cfg,[100],2000000,d,self.request()),2000000,0,True,self.cfg)
        self.assertEqual(p['divider'],2);self.assertEqual(p['config']['positiveTicks'],50000)
        self.assertEqual(p['peer']['positiveTicks'],50);self.assertEqual(p['peer']['restTicks'],5)
        self.assertEqual(self.cfg['positiveTicks'],200)
    def test_fixed_clock_rejects_and_impossible_period_not_hidden(self):
        with self.assertRaisesRegex(ValueError,'自动选择'):choose_clock(lambda d:convert_physical(self.cfg,[100],2000000,d,self.request()),2000000,0,False)
        for req in (self.request(positive_us=5000000),self.request(repetition=100)):
            with self.assertRaisesRegex(ValueError,'均不能'):choose_clock(lambda d:convert_physical(self.cfg,[100],2000000,d,req),2000000,0)
    def test_all_template_clock_searches(self):
        plans=[('双相脉冲',dict(positive=100000,negative=100000,rest=0,frequency=4),2),
               ('正弦',dict(frequency=.01,count=128),4),
               ('三角',dict(rise=500000,fall=500000,frequency=.4,rest=0,count=4),3),
               ('非对称',dict(positive=5000000,negative=5000000,positive_peak=2000,negative_peak=1000,rest=0,frequency=.08),2),
               ('AM 包络',dict(envelope=2,carrier=20,depth=100,silent=0,carrier_gap=0,count=128),1)]
        for name,params,d in plans:
            with self.subTest(name=name):
                params.update(phase=0,peak=2000,normalized_current=True)
                p=choose_clock(lambda div:generate_features(self.cfg,2000000,div,name,params),2000000,0)
                self.assertEqual(p['divider'],d)
    def test_current_divider_retained_and_peer_overflow_rejected(self):
        p=choose_clock(lambda d:convert_physical(self.cfg,[100],2000000,d,self.request()),2000000,3)
        self.assertEqual(p['divider'],3)
        with self.assertRaisesRegex(ValueError,'另一路'):retime(dict(self.cfg,positiveTicks=65535),7,0)
    def test_preparation_only_initializes_when_required_never_starts(self):
        b=defaults(BEGIN_FIELDS);clock=dict(divider=2,output=0)
        jobs=preparation(b,clock,False,None,None)
        self.assertEqual([r.command for r in jobs],['BEGIN','CALINFO','CLOCK'])
        bt=tuple(b.values());self.assertEqual(preparation(b,clock,True,bt,(2,0)),[])
        self.assertEqual([r.command for r in preparation(b,clock,True,bt,(0,0))],['CLOCK'])
        self.assertEqual(preparation(dict(b,sourceHz=2178281),clock,True,bt,(2,0))[0].command,'BEGIN')

    def test_amplitude_error_is_not_misreported_as_clock_problem(self):
        req=self.request(amplitude_ua=[100001])
        with self.assertRaisesRegex(ValueError,'电流上限') as cm:
            choose_clock(lambda d:convert_physical(self.cfg,[100],2000000,d,req),2000000,0)
        self.assertNotIn('均不能',str(cm.exception))
    def test_discharge_cannot_silently_change_clock_domain(self):
        peer=dict(self.cfg,dischargePositive=1)
        with self.assertRaisesRegex(ValueError,'放电时钟域'):
            choose_clock(lambda d:convert_physical(self.cfg,[100],2000000,d,self.request()),2000000,0,True,peer)

if __name__=='__main__':unittest.main()
