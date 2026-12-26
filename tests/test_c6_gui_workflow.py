"""GUI/workflow regression checks. All serial devices in this file are simulated."""
import copy,json,sys,time,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'examples/ESP32C6Bringup/pc'))
import tkinter as tk
import console_base,manual_ui
from manual_ui import ManualConsole
from manual_model import CHECKLIST,REGISTERS
from protocol import Request,preset,generate_samples
from transport import Session,SerialWorker,ProtocolError
from wave_editor import WaveEditor
from physical_config import PhysicalConfig
from wave_features import WaveFeatures, NAMES
from board_panel import led_values
from pin_panel import PIN_DEFAULTS, PIN_ORDER

class GUIWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=tk.Tk();cls.root.withdraw()
    @classmethod
    def tearDownClass(cls):cls.root.destroy()
    def setUp(self):
        self.window=tk.Toplevel(self.root);self.window.withdraw();self.app=ManualConsole(self.window)
        self.notices=patch.object(console_base.messagebox,'showinfo');self.notices.start()
        self.jobs=[]
        self.app.worker=SimpleNamespace(is_alive=lambda:True,submit=lambda name,jobs:self.jobs.append((name,jobs)) or True,close=lambda:None,stop_output=lambda:self.jobs.append(('STOP',[])))
        self.app.connected=True
    def tearDown(self):
        self.notices.stop();self.app.closing=True;self.window.destroy()
    def initialize(self):
        a=self.app;a.on_command(Request('BEGIN',tuple(a.begin_form.get().values())),{})
    def upload(self,ch=1):
        a=self.app;a.waves[ch-1].upload()
        for request in self.jobs[-1][1]:a.on_command(request,{})
    def test_pin_apply_is_explicit_and_resets_only_after_changed_ack(self):
        self.initialize();a=self.app;p=a.pin_panel
        a.on_response(dict(firmware='NNC6521-C6-Manual-1.6',protocol=1,pin_config=True))
        p.response(dict(pin_config_version=1,pins=PIN_DEFAULTS,boost_enabled=False))
        p.variables['en'].set('14');p.variables['boost'].set('22')
        self.assertEqual(self.jobs,[]);self.assertTrue(a.device_initialized)
        p.apply();request=self.jobs[-1][1][0]
        self.assertEqual(request,Request('PINSET',(21,18,15,14,7,6,2,22)))
        self.assertTrue(a.device_initialized)
        reply=dict(pin_config_version=1,pins=p.get(),boost_enabled=False,changed=True,initialized=0)
        a.on_command(request,reply)
        self.assertFalse(a.device_initialized);self.assertFalse(p.dirty)
        self.initialize();a.on_command(request,dict(reply,changed=False,initialized=1))
        self.assertTrue(a.device_initialized)
        count=len(self.jobs);p.variables['boost'].set('21')
        with self.assertRaisesRegex(ValueError,'重复'):p.apply()
        self.assertEqual(len(self.jobs),count);self.assertTrue(a.device_initialized)
        p.variables['boost'].set('12')
        with self.assertRaisesRegex(ValueError,'不可用'):p.apply()

    def test_pin_reply_drain_handles_partial_status_and_keeps_logs(self):
        a=self.app
        a.events.put(('rx',dict(protocol=1,firmware='NNC6521-C6-Manual-1.6',pin_config=True)))
        reply=dict(id=2,ok=True,pin_config_version=1,pins=PIN_DEFAULTS,boost_enabled=False,initialized=0,raw=0,running1=0,running2=0)
        a.events.put(('rx',reply));a.events.put(('connected','SIMULATED'))
        a.drain();self.assertTrue(a.connected);self.assertEqual(a.pin_panel.actual,PIN_DEFAULTS)
        n=len(a.logs)
        # Different pin replies must not be dropped by the INFO-only deduplication filter.
        a.events.put(('rx',dict(reply,id=3,pins=dict(PIN_DEFAULTS,boost=22))))
        a.drain();self.assertGreater(len(a.logs),n);self.assertEqual(a.pin_panel.actual['boost'],22)

    def test_boost_off_uses_applied_pin_even_with_invalid_draft(self):
        self.initialize();a=self.app;p=a.pin_panel
        with self.assertRaisesRegex(ValueError,'不支持'):p.switch(True)
        a.on_response(dict(firmware='NNC6521-C6-Manual-1.6',protocol=1,pin_config=True))
        response=dict(pin_config_version=1,pins=dict(PIN_DEFAULTS,boost=22),boost_enabled=False)
        a.on_command(Request('PININFO'),response);p.switch(True)
        self.assertEqual(self.jobs[-1][1],[Request('BOOST',(1,))])
        a.on_command(Request('BOOST',(1,)),dict(response,boost_enabled=True))
        self.assertTrue(a.device_initialized)
        p.variables['cs'].set('12');a.device_running=[True,False]
        p.switch(False);self.assertEqual(self.jobs[-1][1],[Request('BOOST',(0,))])
        self.assertTrue(a.device_initialized)
        a.on_response(dict(response,running1=0,running2=0,initialized=1))
        self.assertEqual(a.device_running,[False,False]);self.assertTrue(a.device_initialized)
        p.reset();self.assertEqual(str(p.on_button['state']),'disabled')

    def test_pin_settings_roundtrip_is_atomic_and_never_enables_boost(self):
        a=self.app;p=a.pin_panel;p.set(dict(PIN_DEFAULTS,en=14,boost=22))
        with patch.object(console_base.filedialog,'asksaveasfilename',return_value='mock.json'),patch.object(Path,'write_text') as write:
            a.save_system_settings();saved=json.loads(write.call_args.args[0])
        self.assertEqual(saved['pins']['boost'],22);self.assertNotIn('boost_enabled',saved)
        p.set(PIN_DEFAULTS)
        with patch.object(console_base.filedialog,'askopenfilename',return_value='mock.json'),patch.object(Path,'read_text',return_value=json.dumps(saved)):
            a.load_system_settings()
        self.assertEqual(p.get(),saved['pins']);self.assertEqual(self.jobs,[])
        # Polling actual pins after reconnect must not overwrite an imported draft.
        p.response(dict(pin_config_version=1,pins=PIN_DEFAULTS,boost_enabled=False))
        self.assertEqual(p.get(),saved['pins'])
        p.response(dict(PIN_DEFAULTS,boost=23,boost_enabled=False))
        # No HELLO capability yet: random flat dictionaries cannot enable this page.
        self.assertEqual(p.actual['boost'],255)
        a.on_response(dict(protocol=1,firmware='NNC6521-C6-Manual-1.6',pin_config=True))
        p.response(dict(PIN_DEFAULTS,boost=23,boost_enabled=False))
        self.assertEqual(p.actual['boost'],23);self.assertEqual(p.get(),saved['pins'])
        before=p.get();saved['pins']['boost']=saved['pins']['en'];saved['begin']['spiHz']=500000
        previous=a.begin_form.get()
        with patch.object(console_base.filedialog,'askopenfilename',return_value='mock.json'),patch.object(Path,'read_text',return_value=json.dumps(saved)):
            with self.assertRaises(ValueError):a.load_system_settings()
        self.assertEqual(p.get(),before);self.assertEqual(a.begin_form.get(),previous)
    def test_calibrated_upload_uses_returned_codes_and_preserves_start_check(self):
        self.initialize(); a=self.app; panel=a.waves[0]
        with patch.object(console_base.simpledialog, 'askinteger', return_value=2500):
            panel.upload_calibrated()
        jobs=self.jobs[-1][1]
        self.assertEqual(jobs[0].command,'CALINFO')
        self.assertEqual(jobs[-1],Request('CALAPPLY',(1,2,2500)))
        for r in jobs[1:-1]:a.on_command(r,{})
        a.on_command(jobs[-1],dict(gain=1,samples=[0,86],peak_ua=2500,coefficient_na=29000))
        self.assertEqual(panel.get()[1],[0,86])
        self.assertEqual(a.uploaded[1],panel.get())
        a.load_ok.set(True); a.start(1)
        self.assertEqual(self.jobs[-1][1][-1].command,'START')
        panel.preview();self.assertAlmostEqual(panel.plot.records[-1]['current_ua'],-2494)
        panel.target_current.set('3000')
        with self.assertRaisesRegex(ValueError,'电流目标'):a.start(1)
        a.reset_device_state();self.assertIsNone(panel.current_model)

    def test_compatibility_status_and_profile_do_not_claim_factory_calibration(self):
        self.initialize();a=self.app;p=a.waves[0]
        p.current_mode.set(console_base.COMPAT);p.target_current.set('100000');p.allow_clipping.set(True)
        with self.assertRaisesRegex(ValueError,'1.7'):p.upload()
        a.on_response(dict(firmware='NNC6521-C6-Manual-1.7',protocol=1,current_pipeline=1))
        p.upload();jobs=self.jobs[-1][1]
        self.assertEqual(jobs[-1].args,(1,2,100000,1,1))
        for request in jobs[1:-1]:a.on_command(request,{})
        r=dict(samples=[0,255],gain=16,coefficient_na=20000,source=3,calibrated=False,peak_ua=100000,clipped=True,modeled_peak_na=81600000)
        a.on_command(jobs[-1],r);self.assertIn('默认系数',p.current_notice.get());self.assertIn('截顶',p.current_notice.get())
        p.preview();self.assertAlmostEqual(p.plot.records[1]['current_ua'],81600)
        saved=self.export_json(p.save_waveform);self.assertEqual(saved['current']['mode'],console_base.COMPAT)
        self.import_json(a.waves[1].load_waveform,saved)
        self.assertIsNone(a.waves[1].current_model);self.assertEqual(a.waves[1].target_current.get(),'100000')

    def test_pending_upload_does_not_overwrite_new_current_draft(self):
        self.initialize();a=self.app;p=a.waves[0];a.load_ok.set(True)
        p.current_mode.set(console_base.FACTORY);p.target_current.set('2500');p.upload();jobs=self.jobs[-1][1]
        p.target_current.set('3000')
        for request in jobs[1:-1]:a.on_command(request,{})
        a.on_command(jobs[-1],dict(gain=1,samples=[0,86],peak_ua=2500,coefficient_na=29000,source=1))
        self.assertEqual(p.target_current.get(),'3000');self.assertIsNone(p.current_model)
        with self.assertRaises(ValueError):a.start(1)
        p.current_mode.set(console_base.RAW);p.upload();jobs=self.jobs[-1][1]
        p.current_mode.set(console_base.FACTORY)
        for request in jobs:a.on_command(request,{})
        with self.assertRaisesRegex(ValueError,'电流目标'):a.start(1)

    def test_clock_assistant_applies_shared_draft_and_upload_prepares_device(self):
        a=self.app;p=a.waves[0];editor=WaveFeatures(p)
        editor.kind.set('双相脉冲');editor.build_fields()
        editor.variables['positive'].set('100000');editor.variables['negative'].set('100000')
        editor.variables['rest'].set('0');editor.variables['frequency'].set('4')
        editor.calculate();self.assertEqual(editor.candidate_plan['divider'],2)
        self.assertEqual(a.clock_form.get()['divider'],0);self.assertEqual(self.jobs,[])
        editor.apply();self.assertEqual(a.clock_form.get()['divider'],2)
        self.assertEqual(a.waves[1].form.get()['positiveTicks'],50)
        self.assertEqual(self.jobs,[])
        p.upload();jobs=self.jobs[-1][1]
        self.assertEqual([j.command for j in jobs[:3]],['BEGIN','CALINFO','CLOCK'])
        self.assertNotIn('START',[j.command for j in jobs]);self.assertNotIn('ARM',[j.command for j in jobs])
        for request in jobs:
            if request.command=='CALINFO':continue
            reply=dict(samples=[70],gain=1,coefficient_na=28500,peak_ua=2000,source=1) if request.command=='CALAPPLY' else {}
            a.on_command(request,reply)
        self.assertEqual(a.uploaded[1],p.get());self.assertEqual(a.applied_clock,(2,0));self.assertTrue(a.device_initialized)
        p.upload();self.assertNotIn('BEGIN',[j.command for j in self.jobs[-1][1]])
        a.clock_form.variables['divider'].set('3');p.upload()
        self.assertEqual(self.jobs[-1][1][0].command,'CLOCK');self.assertNotIn('BEGIN',[j.command for j in self.jobs[-1][1]])

    def test_clock_assistant_rejects_stale_peer_and_impossible_input(self):
        a=self.app;p=a.waves[0];editor=WaveFeatures(p)
        editor.variables['positive'].set('100000');editor.variables['negative'].set('100000')
        editor.variables['rest'].set('0');editor.variables['frequency'].set('4');editor.calculate()
        a.waves[1].form.variables['positiveTicks'].set('100')
        with self.assertRaisesRegex(ValueError,'另一路'):editor.apply()
        self.assertEqual(a.clock_form.get()['divider'],0);editor.destroy()
        editor=WaveFeatures(p);editor.variables['positive'].set('100000');editor.variables['frequency'].set('1000')
        with self.assertRaisesRegex(ValueError,'均不能'):editor.calculate()
        self.assertEqual(str(editor.apply_button['state']),'disabled');self.assertEqual(self.jobs,[]);editor.destroy()
        a.auto_prepare.set(False)
        with self.assertRaisesRegex(ValueError,'自动'):p.upload()
        a.auto_prepare.set(True);a.device_running=[False,True]
        with self.assertRaisesRegex(ValueError,'停止'):p.upload()

    def test_physical_clock_range_live_and_dc_auto_initialize(self):
        a=self.app;p=a.waves[0];p.set(dict(p.form.get(),positiveTicks=1000),[100])
        editor=PhysicalConfig(p);editor.variables['positive'].set('100000');editor.variables['negative'].set('100000')
        editor.variables['rest'].set('0');editor.repetition_mode.set('频率');editor.change_repetition()
        editor.variables['repetition'].set('4');editor.calculate()
        self.assertEqual(editor.candidate_plan['divider'],2)
        editor.clock_assist.refresh();self.assertIn('频率范围',editor.clock_assist.hint.get())
        editor.clock_assist.auto.set(False)
        with self.assertRaisesRegex(ValueError,'自动选择'):editor.calculate()
        editor.clock_assist.auto.set(True);editor.calculate();editor.apply()
        d=a.dc_panel;d.current.set('60');d.configure_dc();jobs=self.jobs[-1][1]
        self.assertEqual(jobs[0].command,'BEGIN')
        for request in jobs:
            if request.command=='CALINFO':continue
            a.on_command(request,dict(samples=[131],gain=16,coefficient_na=28619,peak_ua=60000,source=1) if request.command=='CALAPPLY' else {})
        self.assertIsNotNone(d.configured);self.assertTrue(a.device_initialized)

    def test_manual_clock_still_works_with_auto_prepare_disabled(self):
        a=self.app;a.auto_prepare.set(False);a.clock_form.variables['divider'].set('2')
        a.clock()
        self.assertEqual([r.command for r in self.jobs[-1][1]],['BEGIN','CALINFO','CLOCK'])
        self.initialize();a.clock()
        self.assertEqual([r.command for r in self.jobs[-1][1]],['CLOCK'])
        a.device_running=[True,False]
        with self.assertRaisesRegex(ValueError,'停止'):a.clock()
    def test_start_requires_current_uploaded_config(self):
        a=self.app;a.load_ok.set(True)
        with self.assertRaises(ValueError):a.start(1)
        self.initialize();self.upload();a.start(1)
        self.assertEqual([r.command for r in self.jobs[-1][1]],['ARM','START'])
        a.waves[0].form.variables['gain'].set('2')
        with self.assertRaisesRegex(ValueError,'参数已修改'):a.start(1)
        self.upload();a.start(1)
        a.clock_form.variables['divider'].set('1')
        with self.assertRaisesRegex(ValueError,'时钟'):a.start(1)

    def test_dc_configure_start_stop_and_edits(self):
        self.initialize();a=self.app;p=a.dc_panel
        a.on_response(dict(firmware='NNC6521-C6-Manual-1.5',protocol=1,continuous_dc=True))
        p.channel.set('CH2');p.direction.set('反向');p.current.set('2.5')
        p.configure_dc();jobs=self.jobs[-1][1]
        self.assertFalse(any(j.command in ('ARM','START','DCSTART') for j in jobs))
        for r in jobs[1:-1]:a.on_command(r,{})
        a.on_command(jobs[-1],dict(gain=1,samples=[86],peak_ua=2500,coefficient_na=29000))
        self.assertEqual(p.configured,(2,'反向',2500,console_base.FACTORY,False))
        self.assertEqual(a.waves[1].get()[0]['positiveEnabled'],0)
        with self.assertRaisesRegex(ValueError,'假负载'):p.start()
        a.load_ok.set(True);p.start()
        self.assertEqual([r.command for r in self.jobs[-1][1]],['LEAD','CLEAR','ARM','DCSTART'])
        self.assertEqual(self.jobs[-1][1][-1].args,(2,))
        p.current.set('3')
        with self.assertRaisesRegex(ValueError,'已修改'):p.start()
        p.current.set('2.5');a.waves[1].form.variables['negativeTicks'].set('123')
        with self.assertRaises(ValueError):p.start()
        p.stop();self.assertEqual(self.jobs[-1][1],[Request('STOP',(0,))])
        a.reset_device_state();self.assertIsNone(p.configured)

    def test_dc_legacy_capability_and_fault_no_restart(self):
        a=self.app;p=a.dc_panel;self.initialize()
        a.on_response(dict(firmware='NNC6521-C6-Manual-1.4',protocol=1))
        with self.assertRaisesRegex(ValueError,'1.5'):p.start()
        before=len(self.jobs)
        a.on_response(dict(event='stopped',reason='heartbeat_timeout',running1=0,running2=0))
        self.assertIn('不会自动重启',p.status.get());self.assertEqual(len(self.jobs),before)
    def test_dual_start_requires_both_channels(self):
        self.initialize();self.upload();self.app.load_ok.set(True)
        with self.assertRaisesRegex(ValueError,'CH2'):self.app.start(3)
        self.upload(2);self.app.start(3)
        self.assertEqual(self.jobs[-1][1][-1].args,(3,500))
    def test_busy_reject_does_not_change_upload_snapshot(self):
        self.initialize();self.app.worker.submit=lambda *args:False
        self.app.waves[0].upload();self.assertEqual(self.app.pending_uploads,{})
    def test_board_led_is_capability_gated_and_does_not_start_nnc(self):
        a=self.app;p=a.board_panel
        with self.assertRaises(ValueError):p.apply()
        p.confirmed(Request('BOARDINFO'),dict(board_protocol=1,capabilities={'led':True},led_pin=19,led_rgb=[128]*3))
        p.apply();self.assertEqual(self.jobs[-1][1],[Request('BOARDLED',(128,128,128))])
        self.assertFalse(a.device_initialized)
        p.apply(off=True);self.assertEqual(self.jobs[-1][1],[Request('BOARDLED',(0,0,0))])
        before=len(self.jobs);p.inputs[0].set('999')
        with self.assertRaises(ValueError):p.apply()
        self.assertEqual(len(self.jobs),before)
        a.disconnect();self.assertFalse(p.led_supported)
    def test_board_unknown_firmware_and_rgb_rounding(self):
        p=self.app.board_panel
        p.confirmed(Request('BOARDINFO'),dict(board_protocol=1,capabilities={'led':True},led_pin=18))
        self.assertFalse(p.led_supported)
        p.rejected(Request('BOARDINFO'));self.assertIn('拒绝',p.state.get())
        self.assertEqual(led_values(255,128,0,50),(128,64,0))
        self.assertEqual(led_values(255,255,255,0),(0,0,0))
        for args in [(256,0,0,10),(0,0,0,101),(0,0,0,'nan')]:
            with self.assertRaises(ValueError):led_values(*args)
    def test_compatible_snapshots(self):
        self.initialize()
        for capable, count in ((False,84),(True,86)):
            self.app.lead_low_supported=capable
            self.app.snapshot()
            regs=[r.args for r in self.jobs[-1][1]]
            self.assertEqual(len(regs),count)
            self.assertEqual((0,0x33) in regs,capable)
            self.assertEqual((0,0x34) in regs,capable)

    def test_low_threshold_capability_and_legacy_high_mode(self):
        self.initialize();a=self.app
        a.lead_form.variables['mask'].set('1')
        a.lead_settings.configure()
        self.assertEqual(len(self.jobs[-1][1][0].args),9)
        a.lead_form.variables['mode'].set('2')
        a.lead_form.variables['low'].set('257')
        with self.assertRaisesRegex(ValueError,'1.9'):a.lead_settings.configure()
        a.on_response(dict(protocol=1,firmware='NNC6521-C6-Manual-1.9',lead_low=True))
        a.lead_settings.configure()
        req=self.jobs[-1][1][0]
        self.assertEqual((len(req.args),req.args[9]),(10,257))
        a.on_command(req,{})
        self.assertIn('低阈值 257',a.lead_settings.applied.get())
        a.lead_settings.set(dict(dynamic=True))
        with self.assertRaisesRegex(ValueError,'手动低阈值'):a.lead_settings.configure()

    def test_dynamic_lead_start_uses_uploaded_channel_and_precedes_arm(self):
        a=self.app;self.initialize();self.upload(1);a.load_ok.set(True)
        a.lead_form.variables['mask'].set('3')
        a.lead_settings.set(dict(dynamic=True))
        before=len(self.jobs)
        self.root.update()
        self.assertEqual(len(self.jobs),before)
        a.start(1)
        commands=self.jobs[-1][1]
        self.assertEqual([r.command for r in commands],['LEAD','ARM','START'])
        self.assertEqual(commands[0].args[:2],(1,32))
        a.on_command(commands[0],{})
        self.assertIn('数字阈值 32',a.lead_settings.applied.get())
        self.assertEqual(a.lead_form.get()['mask'],3)
    def test_dynamic_invalid_calibration_does_not_send_or_stop(self):
        a=self.app;self.initialize();self.upload();a.load_ok.set(True)
        a.lead_form.variables['mask'].set('1')
        a.lead_settings.set(dict(dynamic=True,track_vdac=True))
        before=len(self.jobs)
        with self.assertRaisesRegex(ValueError,'每码电压'):a.start(1)
        self.assertEqual(len(self.jobs),before);self.assertTrue(a.device_initialized)
        a.lead_settings.set(dict(dynamic=True))
        a.device_running=[True,False]
        with self.assertRaisesRegex(ValueError,'停止'):a.lead_settings.configure()
        self.assertEqual(len(self.jobs),before)
    def test_lead_settings_roundtrip_and_legacy_defaults(self):
        a=self.app
        old=self.export_json(a.save_system_settings)
        del old['lead']['low']
        for mode,expected in ((2,33),(0,16),(1,16)):
            old['lead'].update(mode=mode,threshold=33)
            self.import_json(a.load_system_settings,copy.deepcopy(old))
            self.assertEqual(a.lead_form.get()['low'],expected)
        self.assertFalse(self.jobs)
        a.lead_settings.set(dict(sr1=33,sr2=10,lsb1=2.5,offset1=1,dynamic=True,ratio=30))
        expected=a.lead_settings.get();saved=self.export_json(a.save_system_settings)
        a.lead_settings.set({})
        self.import_json(a.load_system_settings,saved)
        self.assertEqual(a.lead_settings.get(),expected);self.assertEqual(self.jobs,[])
        del saved['lead_settings']
        self.import_json(a.load_system_settings,saved)
        self.assertFalse(a.lead_settings.get()['dynamic']);self.assertIsNone(a.lead_settings.get()['lsb1'])
        saved['lead_settings']={'sr1':0};saved['duration_ms']=987
        with self.assertRaises(ValueError):self.import_json(a.load_system_settings,saved)
        self.assertEqual(a.duration.get(),'500')
    def test_rejected_operation_keeps_state_but_failed_apply_invalidates_channel(self):
        a=self.app;self.initialize();self.upload(1);self.upload(2)
        a.device_running=[True,False]
        a.events.put(('error','Stop output first'))
        a.events.put(('command_rejected',Request('CLOCK',(0,0))))
        a.drain()
        self.assertTrue(a.device_initialized);self.assertEqual(a.device_running,[True,False])
        self.assertEqual(set(a.uploaded),{1,2})
        a.pending_uploads[1]=a.waves[0].get()
        a.events.put(('command_rejected',Request('APPLY',(1,2))))
        a.drain()
        self.assertEqual(set(a.uploaded),{2});self.assertEqual(a.pending_uploads,{})
        self.assertTrue(a.device_initialized)
        self.assertFalse(any(name=='STOP' for name,_ in self.jobs))
    def test_new_begin_and_shutdown_invalidate_upload(self):
        self.initialize();self.upload();self.assertIn(1,self.app.uploaded)
        self.initialize();self.assertEqual(self.app.uploaded,{})
        self.upload();self.app.on_response({'event':'shutdown','reason':'duration_elapsed'})
        self.assertFalse(self.app.device_initialized);self.assertEqual(self.app.uploaded,{})
    def test_normal_completion_keeps_upload_and_allows_restart(self):
        a=self.app;self.initialize();self.upload();a.load_ok.set(True)
        a.on_command(Request('START',(1,500)),{})
        a.on_response({'event':'stopped','reason':'duration_elapsed','running1':0,'running2':0})
        self.assertTrue(a.device_initialized);self.assertIn(1,a.uploaded)
        a.start(1);self.assertEqual([r.command for r in self.jobs[-1][1]],['ARM','START'])
    def test_latched_permission_and_uncheck_stop(self):
        a=self.app;a.load_ok.set(True)
        a.log_line('rx: '+json.dumps({'event':'shutdown','reason':'duration_elapsed'}))
        self.assertTrue(a.load_ok.get())
        a.load_ok.set(False);a.output_permission_changed();self.assertEqual(self.jobs[-1][0],'STOP')
        a.load_ok.set(True);a.disconnect();self.assertFalse(a.load_ok.get());self.assertFalse(a.connected)
    def test_generator_preserves_settings_and_validates_conflict(self):
        p=self.app.waves[0];p.form.variables['gain'].set('2');p.form.variables['positiveTicks'].set('333')
        p.form.variables['asymmetric'].set('1');p.preset.set('三角');p.generate()
        c,d=p.get();self.assertEqual((c['gain'],c['positiveTicks'],c['asymmetric'],len(d)),(2,333,1,128))
        before=p.get();p.preset.set('AM 包络')
        with self.assertRaises(ValueError):p.generate()
        self.assertEqual(p.get(),before)
    def test_real_asymmetric_checkbox_converts_two_samples(self):
        for p in self.app.waves:
            before_jobs=len(self.jobs);p.form.checkbuttons['asymmetric'].invoke()
            c,data=p.get()
            self.assertEqual(c['asymmetric'],1);self.assertEqual(data,([0]*32+[40]*32)*2)
            self.assertEqual(c['positiveTicks'],200);self.assertEqual(len(self.jobs),before_jobs)
            p.preview();p.edit_shape();self.assertTrue(p.editor.asymmetric);p.editor.destroy()
            p.generate();self.assertEqual(p.get()[0]['asymmetric'],1)
    def test_asymmetric_toggle_preserves_existing_128_samples(self):
        p=self.app.waves[0];c,d=preset('非对称');c['asymmetric']=0;p.set(c,d)
        p.form.checkbuttons['asymmetric'].invoke();self.assertEqual(p.get()[1],d)
        p.form.checkbuttons['asymmetric'].invoke();self.assertEqual(p.get()[1],d)
    def test_asymmetric_toggle_conflict_restores_checkbox(self):
        p=self.app.waves[0];p.set(*preset('AM 包络'));before=p.get()
        with patch.object(console_base.messagebox,'showerror') as error:
            p.form.checkbuttons['asymmetric'].invoke();error.assert_called_once()
        self.assertEqual(p.get(),before)
    def test_editor_repairs_amplitude_and_converts_asymmetric_draft(self):
        p=self.app.waves[0];p.form.variables['asymmetric'].set('1')
        p.form.variables['maxCurrentMicroamps'].set('100')
        e=WaveEditor(p);self.assertEqual(len(e.data),128)
        e.data=[0]*128;e.apply();self.assertEqual(p.get()[1],[0]*128)
    def test_editor_conflict_and_resize_do_not_overwrite_input(self):
        p=self.app.waves[0];e=WaveEditor(p)
        self.assertEqual(len(e.data),128)
        e.count.set('80');e.value.set('12');e.render(update_controls=False)
        self.assertEqual((e.count.get(),e.value.get()),('80','12'))
        p.samples.delete('1.0','end');p.samples.insert('1.0','0, 20')
        with self.assertRaisesRegex(ValueError,'旧草稿'):e.apply()
        self.assertEqual(p.read_samples(),[0,20]);e.destroy()
    def test_editor_peak_undo_and_phase_isolation(self):
        p=self.app.waves[0];p.set(*preset('非对称'));e=WaveEditor(p)
        original=list(e.data);e.phase.current(1);e.change_phase()
        e.shape.set('三角');e.peak.set('40');e.generate()
        self.assertEqual(max(e.data[64:]),40);self.assertEqual(e.data[:64],original[:64])
        e.undo();self.assertEqual(e.data,original);e.destroy()
    def test_editor_draw_generation_copy_and_undo_obey_live_limits(self):
        p=self.app.waves[0];p.set(*preset('非对称'))
        p.form.variables['maxCurrentMicroamps'].set('2550')
        p.form.variables['negativeOffset'].set('80')
        e=WaveEditor(p)
        self.assertEqual(e.current_limit(),100)
        left,top,right,bottom=e.plot_bounds()
        e.begin_draw(SimpleNamespace(x=left,y=top-100))
        e.drag_draw(SimpleNamespace(x=right,y=top-100));e.end_draw()
        self.assertEqual(max(e.data[:64]),100)
        e.copy_phase();self.assertEqual(max(e.data[64:]),20)
        e.phase.current(1);e.change_phase();e.peak.set('255');e.generate()
        self.assertEqual(max(e.data[64:]),20)
        p.form.variables['negativeOffset'].set('90');self.root.update()
        self.assertEqual(e.current_limit(),10);self.assertLessEqual(max(e.data[64:]),10)
        e.undo();self.assertLessEqual(max(e.data[64:]),10)
        e.apply();p.get();self.assertEqual(self.jobs,[])
    def test_editor_impossible_offset_blocks_drawing_immediately(self):
        p=self.app.waves[0];e=WaveEditor(p)
        p.form.variables['maxCurrentMicroamps'].set('1')
        p.form.variables['positiveOffset'].set('1');self.root.update()
        self.assertIn('不能绘制',e.canvas.itemcget(e.canvas.find_all()[0],'text'))
        before=list(e.data);e.begin_draw(SimpleNamespace(x=200,y=20))
        self.assertEqual(e.data,before);self.assertEqual(str(e.apply_button['state']),'disabled')
        e.destroy()
    def test_load_system_settings_cancel_preserves_expert_option(self):
        a=self.app;a.raw_output.set(True)
        with patch.object(console_base.filedialog,'askopenfilename',return_value=''):a.load_system_settings()
        self.assertTrue(a.raw_output.get())
    def test_malformed_config_is_atomic(self):
        a=self.app;before=a.waves[0].get();before_begin=a.begin_form.get()
        data=json.loads((ROOT/'examples/ESP32C6Bringup/pc/profiles/first_biphasic.json').read_text(encoding='utf8'))
        data['begin']['spiHz']=2000000;data['duration_ms']=0
        with patch.object(console_base.filedialog,'askopenfilename',return_value='mock.json'),patch.object(Path,'read_text',return_value=json.dumps(data)):
            with self.assertRaises(ValueError):a.load_system_settings()
        self.assertEqual(a.waves[0].get(),before);self.assertEqual(a.begin_form.get(),before_begin)
    def test_save_rejects_invalid_duration(self):
        self.app.duration.set('0')
        with self.assertRaises(ValueError):self.app.save_system_settings()
    def test_all_dialogs_use_application_directory(self):
        a=self.app
        for action,method in [(a.load_system_settings,'askopenfilename'),(a.save_system_settings,'asksaveasfilename'),(a.waves[0].load_waveform,'askopenfilename'),(a.waves[1].save_waveform,'asksaveasfilename'),(a.export_log,'asksaveasfilename'),(a.open_script,'askopenfilename'),(a.save_script,'asksaveasfilename'),(a.import_acceptance,'askopenfilename'),(a.export_acceptance,'asksaveasfilename')]:
            with patch.object(console_base.filedialog,method,return_value='') as dialog:
                action();self.assertEqual(Path(dialog.call_args.kwargs['initialdir']),ROOT/'examples/ESP32C6Bringup/pc')
    def test_acceptance_switch_and_export_keep_draft(self):
        a=self.app;a.checktree.selection_set('0');a.select_check()
        a.check_notes.insert('1.0','measured note');a.check_result.set('通过')
        a.checktree.selection_set('1');a.select_check()
        self.assertEqual(a.results[CHECKLIST[0][0]],{'status':'通过','notes':'measured note'})
        a.check_notes.insert('1.0','pending note')
        with patch.object(manual_ui.filedialog,'asksaveasfilename',return_value='mock.json'),patch.object(Path,'write_text') as write:
            a.export_acceptance();saved=json.loads(write.call_args.args[0])
        self.assertEqual(saved['results'][CHECKLIST[1][0]]['notes'],'pending note')
        self.assertIn('setup_notes',saved);self.assertNotIn('user_reported_initial_setup',saved)
    def test_malformed_acceptance_import_is_atomic(self):
        a=self.app;before=copy.deepcopy(a.results);items=copy.deepcopy(a.results)
        items[CHECKLIST[0][0]]={'status':'通过','notes':'new'};items[CHECKLIST[-1][0]]=None
        with patch.object(manual_ui.filedialog,'askopenfilename',return_value='mock.json'),patch.object(Path,'read_text',return_value=json.dumps({'schema':1,'results':items})):
            with self.assertRaises(ValueError):a.import_acceptance()
        self.assertEqual(a.results,before)
    def test_expert_session_permissions_and_wait_bounds(self):
        a=self.app;self.initialize();a.raw_output.set(True)
        with self.assertRaises(ValueError):a.raw_requests()
        a.load_ok.set(True);self.assertEqual(a.raw_requests()[0].command,'ARM')
        a.raw_ms.set('500');a.script.delete('1.0','end');a.script.insert('1.0','WAIT 500')
        with self.assertRaisesRegex(ValueError,'等待'):a.run_script()
        a.live_raw=True;a.raw_output.set(False);a.raw_permission_changed();self.assertEqual(self.jobs[-1][0],'STOP')
    def test_fields_require_read_and_reset_cache(self):
        a=self.app;a.live_raw=True
        with self.assertRaisesRegex(ValueError,'先读取'):a.write_fields()
        a.last_read[(0,1)]=1;a.on_command(Request('BEGIN',(1000000,2000000,100,20,5)),{})
        self.assertEqual(a.last_read,{});self.assertFalse(a.live_raw)
    def test_late_readback_does_not_overwrite_field_edit(self):
        a=self.app;a.field_vars['PMU使能'].set('1')
        a.log_line('rx: '+json.dumps({'bank':0,'address':1,'value':0}))
        self.assertEqual(a.field_vars['PMU使能'].get(),'1');self.assertEqual(a.last_read[(0,1)],0)
    def import_json(self, action, data):
        with patch.object(console_base.filedialog,'askopenfilename',return_value='mock.json'),patch.object(Path,'read_text',return_value=json.dumps(data)):
            return action()
    def export_json(self, action):
        with patch.object(console_base.filedialog,'asksaveasfilename',return_value='mock.json'),patch.object(Path,'write_text') as write:
            action();return json.loads(write.call_args.args[0])
    def system_state(self):
        a=self.app
        return [f.get() for f in (a.begin_form,a.clock_form,a.lead_form,a.lvd_form,a.irq_form)]+[a.duration.get()]
    def test_system_roundtrip_does_not_touch_waves_permissions_or_device(self):
        a=self.app;a.duration.set('1234');a.begin_form.variables['spiHz'].set('2000000')
        expected=self.system_state();saved=self.export_json(a.save_system_settings)
        self.assertNotIn('waves',saved)
        a.duration.set('500');a.begin_form.variables['spiHz'].set('1000000')
        a.waves[0].set(*preset('非对称'));a.waves[1].set(*preset('AM 包络'))
        waves=[p.get() for p in a.waves]
        a.raw_output.set(True);a.load_ok.set(True);a.raw_allowed.set(True)
        self.import_json(a.load_system_settings,saved)
        self.assertEqual(self.system_state(),expected);self.assertEqual([p.get() for p in a.waves],waves)
        self.assertTrue(a.raw_output.get());self.assertTrue(a.load_ok.get());self.assertTrue(a.raw_allowed.get());self.assertEqual(self.jobs,[])
    def test_wave_roundtrip_cross_channel_preserves_system_and_source(self):
        a=self.app;a.waves[0].set(*preset('非对称'));expected=a.waves[0].get()
        saved=self.export_json(a.waves[0].save_waveform)
        self.assertEqual(set(saved),{'schema','kind','config','samples','current'})
        before=self.system_state();a.raw_output.set(True);a.load_ok.set(True);a.raw_allowed.set(True)
        self.import_json(a.waves[1].load_waveform,saved)
        self.assertEqual(a.waves[1].get(),expected);self.assertEqual(a.waves[0].get(),expected)
        self.assertEqual(self.system_state(),before);self.assertEqual(self.jobs,[])
        self.assertTrue(a.raw_output.get());self.assertTrue(a.load_ok.get());self.assertTrue(a.raw_allowed.get())
    def test_import_wrong_kind_and_bad_wave_are_atomic(self):
        a=self.app;system=self.export_json(a.save_system_settings);wave=self.export_json(a.waves[0].save_waveform)
        before=self.system_state();waves=[p.get() for p in a.waves]
        for action,data in [(a.load_system_settings,wave),(a.waves[0].load_waveform,system)]:
            with self.assertRaises(ValueError):self.import_json(action,data)
        for corrupt in ('samples','config'):
            bad=copy.deepcopy(wave);bad[corrupt]=None
            with self.assertRaises(ValueError):self.import_json(a.waves[0].load_waveform,bad)
        bad=copy.deepcopy(wave);bad['config']['asymmetric']=1
        with self.assertRaises(ValueError):self.import_json(a.waves[0].load_waveform,bad)
        del wave['config']['gain']
        with self.assertRaises(ValueError):self.import_json(a.waves[0].load_waveform,wave)
        self.assertEqual(self.system_state(),before);self.assertEqual([p.get() for p in a.waves],waves);self.assertEqual(self.jobs,[])
    def test_legacy_imports_only_selected_part(self):
        a=self.app
        legacy=json.loads((ROOT/'examples/ESP32C6Bringup/pc/profiles/first_biphasic.json').read_text(encoding='utf8'))
        a.waves[0].set(*preset('三角'));before=a.waves[0].get()
        legacy['waves'][0]=None;legacy['duration_ms']=1234
        self.import_json(a.load_system_settings,legacy)
        self.assertEqual(a.waves[0].get(),before);self.assertEqual(a.duration.get(),'1234')
        legacy['begin']=None;legacy['waves'][1]['config']['gain']=2
        system=self.system_state();other=a.waves[1].get()
        with patch.object(console_base.simpledialog,'askinteger',return_value=2):
            self.import_json(a.waves[0].load_waveform,legacy)
        self.assertEqual(a.waves[0].get()[0]['gain'],2);self.assertEqual(a.waves[1].get(),other)
        self.assertEqual(self.system_state(),system);self.assertEqual(self.jobs,[])
    def test_cancel_wave_import_and_legacy_channel_selection(self):
        a=self.app;before=[p.get() for p in a.waves]
        with patch.object(console_base.filedialog,'askopenfilename',return_value=''):
            a.waves[0].load_waveform()
        legacy=json.loads((ROOT/'examples/ESP32C6Bringup/pc/profiles/first_biphasic.json').read_text(encoding='utf8'))
        with patch.object(console_base.simpledialog,'askinteger',return_value=None):
            self.import_json(a.waves[1].load_waveform,legacy)
        self.assertEqual([p.get() for p in a.waves],before);self.assertEqual(self.jobs,[])
    def test_each_export_ignores_invalid_unrelated_draft(self):
        a=self.app;a.waves[1].form.variables['gain'].set('invalid')
        self.export_json(a.save_system_settings)
        a.duration.set('invalid');a.begin_form.variables['spiHz'].set('invalid')
        self.export_json(a.waves[0].save_waveform)
    def test_bundled_split_profiles(self):
        base=ROOT/'examples/ESP32C6Bringup/pc/profiles'
        self.import_json(self.app.load_system_settings,json.loads((base/'system_defaults.json').read_text()))
        self.import_json(self.app.waves[0].load_waveform,json.loads((base/'first_biphasic_waveform.json').read_text()))
        self.assertEqual(self.app.waves[0].get()[1],[0,40]);self.assertEqual(self.app.duration.get(),'500')
    def test_timing_follows_manual_samples_clock_and_system_import(self):
        a=self.app;p=a.waves[0];self.root.update()
        self.assertIn('周期 10 ms / 100 Hz',p.timing.text.get())
        p.samples.delete('1.0','end');p.samples.insert('1.0','0, 10, 20, 40');self.root.update()
        self.assertIn('正半周 4 点 × 100 µs = 400 µs',p.timing.text.get())
        a.clock_form.variables['divider'].set('1');self.root.update()
        self.assertIn('4 点 × 200 µs = 800 µs',p.timing.text.get())
        a.begin_form.variables['sourceHz'].set('4000000');self.root.update()
        self.assertIn('4 点 × 100 µs = 400 µs',p.timing.text.get())
        a.waves[1].set(*preset('非对称'));self.root.update()
        self.assertIn('正半周 64 点',a.waves[1].timing.text.get())
        a.duration.set('1234');self.root.update();self.assertIn('单次输出 1234 ms',p.timing.text.get())
        self.assertEqual(self.jobs,[])
    def test_invalid_timing_clears_stale_result_and_recovers_without_modal(self):
        p=self.app.waves[0];self.root.update()
        with patch.object(console_base.messagebox,'showerror') as error:
            p.form.variables['positiveTicks'].set('');self.root.update()
            self.assertIn('暂不可计算',p.timing.text.get());self.assertNotIn('100 Hz',p.timing.text.get())
            p.form.variables['positiveTicks'].set('200');self.root.update()
            self.assertIn('100 Hz',p.timing.text.get());error.assert_not_called()
        p.form.variables['gain'].set('invalid');self.root.update()
        self.assertIn('100 Hz',p.timing.text.get())
    def test_editor_timing_uses_draft_count_and_removes_clock_traces_on_close(self):
        a=self.app;p=a.waves[0];source=a.begin_form.variables['sourceHz']
        before=len(source.trace_info());e=WaveEditor(p);self.root.update()
        self.assertIn('128 点 × 100 µs = 12.8 ms',e.timing.text.get())
        self.assertEqual(len(source.trace_info()),before+1)
        e.count.set('32');e.resize_data();self.root.update()
        self.assertIn('32 点 × 100 µs = 3.2 ms',e.timing.text.get())
        a.clock_form.variables['divider'].set('1');self.root.update()
        self.assertIn('32 点 × 200 µs = 6.4 ms',e.timing.text.get())
        self.assertEqual(len(p.read_samples()),2)
        e.destroy();self.assertEqual(len(source.trace_info()),before);self.assertEqual(self.jobs,[])
    def test_physical_units_preview_and_apply_only_current_channel(self):
        a=self.app;p=a.waves[0];system=self.system_state();other=a.waves[1].get()
        e=PhysicalConfig(p);e.units['positive'].set('ms');e.variables['positive'].set('0.5')
        e.repetition_mode.set('频率');e.change_repetition();e.variables['repetition'].set('200')
        e.scale.set(True);e.amplitude_state();e.units['peak0'].set('mA');e.variables['peak0'].set('10')
        before=p.get();e.calculate();self.assertEqual(p.get(),before)
        self.assertIn('上传时',e.output.get('1.0','end'));e.apply()
        c,data=p.get();self.assertEqual(c['positiveTicks'],500);self.assertEqual(c['gain'],1)
        self.assertEqual(data,[0,255]);self.assertEqual(p.current_mode.get(),console_base.FACTORY);self.assertEqual(p.target_current.get(),'10000')
        self.assertEqual(a.waves[1].get(),other)
        self.assertEqual(self.system_state(),system);self.assertEqual(self.jobs,[])
    def test_physical_invalidates_preview_and_rejects_stale_parent(self):
        p=self.app.waves[0];e=PhysicalConfig(p);e.calculate();self.assertIsNotNone(e.candidate)
        e.variables['rest'].set('20');self.assertIsNone(e.candidate)
        with self.assertRaisesRegex(ValueError,'先计算'):e.apply()
        e.calculate();p.form.variables['gain'].set('2')
        with self.assertRaisesRegex(ValueError,'主窗口'):e.apply()
        e.destroy();self.assertEqual(p.get()[0]['gain'],2);self.assertEqual(self.jobs,[])
    def test_physical_time_mode_cancel_and_clock_change(self):
        p=self.app.waves[0];before=p.get();e=PhysicalConfig(p)
        e.time_mode.set('点间隔');e.change_time_mode();self.assertEqual(e.variables['positive'].get(),'100')
        e.time_mode.set('半周总时长');e.change_time_mode();self.assertEqual(e.variables['positive'].get(),'200')
        self.app.clock_form.variables['divider'].set('1')
        with self.assertRaisesRegex(ValueError,'主窗口'):e.calculate()
        e.destroy();self.assertEqual(p.get(),before);self.assertEqual(self.jobs,[])
    def test_physical_switch_repetition_preserves_edited_target(self):
        e=PhysicalConfig(self.app.waves[0]);e.variables['positive'].set('400');e.variables['repetition'].set('390')
        e.repetition_mode.set('周期');e.change_repetition()
        self.assertEqual(e.variables['repetition'].get(),'1000')
        e.repetition_mode.set('频率');e.change_repetition()
        self.assertEqual(e.variables['repetition'].get(),'1000');self.assertEqual(e.units['repetition'].get(),'Hz')
        e.repetition_mode.set('静默时间');e.change_repetition()
        self.assertEqual(e.variables['repetition'].get(),'390')
        e.calculate();e.destroy();self.assertEqual(self.jobs,[])
    def test_wave_feature_each_type_generate_apply_preserves_other_settings(self):
        a=self.app;system=self.system_state();other=a.waves[1].get()
        a.load_ok.set(True);a.raw_output.set(True)
        for name in NAMES:
            with self.subTest(name=name):
                a.waves[0].preset.set(name);a.waves[0].edit_features();e=a.waves[0].feature_editor
                self.assertIsInstance(e,WaveFeatures);self.assertEqual(e.active_kind,name)
                before=a.waves[0].get();e.calculate();self.assertEqual(a.waves[0].get(),before)
                expected=e.candidate;e.apply();self.assertEqual(a.waves[0].get(),expected)
                self.assertEqual(a.waves[0].preset.get(),name)
        self.assertEqual(self.system_state(),system);self.assertEqual(a.waves[1].get(),other)
        self.assertTrue(a.load_ok.get());self.assertTrue(a.raw_output.get());self.assertEqual(self.jobs,[])
    def test_physical_default_opens_current_array_without_regeneration(self):
        p=self.app.waves[0];p.set(*preset('非对称'));before=p.get()
        p.edit_physical();e=p.physical_editor
        self.assertIsInstance(e,PhysicalConfig);e.calculate();self.assertEqual(e.candidate,before)
        p.edit_physical();self.assertIs(p.physical_editor,e)
        self.assertEqual(p.get(),before);self.assertEqual(self.jobs,[]);e.destroy()
    def test_wave_feature_type_switch_retains_drafts_and_clears_preview(self):
        p=self.app.waves[0];before=p.get();e=WaveFeatures(p)
        e.variables['positive'].set('300');e.calculate()
        e.kind.set('非对称');e.build_fields();self.assertIsNone(e.candidate)
        self.assertIn('positive_shape',e.variables);e.variables['negative_shape'].set('三角');e.calculate()
        e.kind.set('AM 包络');e.build_fields();self.assertIn('depth',e.variables)
        e.units['carrier'].set('kHz');e.variables['carrier'].set('20');e.calculate()
        self.assertEqual(e.candidate[0]['alternatingPeriodTicks'],100)
        e.kind.set('双相脉冲');e.build_fields();self.assertEqual(e.variables['positive'].get(),'300')
        self.assertIsNone(e.candidate)
        e.destroy();self.assertEqual(p.get(),before);self.assertEqual(self.jobs,[])
    def test_wave_feature_stale_clock_and_failed_preview_cannot_apply(self):
        p=self.app.waves[0];before=p.get();e=WaveFeatures(p);e.calculate()
        e.variables['frequency'].set('1000000')
        with self.assertRaises(ValueError):e.calculate()
        with self.assertRaises(ValueError):e.apply()
        self.assertIsNone(e.candidate);e.variables['frequency'].set('100');e.calculate()
        self.app.clock_form.variables['divider'].set('1')
        with self.assertRaisesRegex(ValueError,'主窗口'):e.apply()
        e.destroy();self.assertEqual(p.get(),before);self.assertEqual(self.jobs,[])
    def test_preview_marks_all_samples_and_updates_without_upload(self):
        p=self.app.waves[0];p.set(*preset('非对称'));self.root.update()
        self.assertEqual(len(p.plot.records),128)
        self.assertEqual(len(p.canvas.find_withtag('sample_dot')),128)
        self.assertEqual(len(p.canvas.find_withtag('sample_hold')),128)
        p.form.variables['positiveShift'].set('1');self.root.update()
        self.assertEqual(p.plot.records[4]['effective'],20);self.assertEqual(self.jobs,[])
    def test_am_carrier_table_locate_and_invalid_input_clear_old_plot(self):
        p=self.app.waves[0];p.set(*preset('AM 包络'));self.root.update()
        self.assertTrue(p.canvas.find_withtag('carrier'))
        self.assertIn('名义',p.plot.notice.get())
        p.plot.open_table();self.root.update();self.assertEqual(len(p.plot.tree.get_children()),8)
        p.plot.tree.selection_set('2');p.plot.locate();self.root.update()
        self.assertEqual(p.plot.scope.get(),'选中样点');self.assertEqual(p.plot.selected.get(),2)
        self.assertEqual(p.plot.domain(),(2000,3000));self.assertEqual(len(p.canvas.find_withtag('sample_dot')),1)
        self.assertIn('数组[2]',p.plot.detail.get())
        p.plot.carrier.set(False);p.plot.draw();self.assertFalse(p.canvas.find_withtag('carrier'))
        p.samples.delete('1.0','end');p.samples.insert('1.0','bad');self.root.update()
        self.assertEqual(p.plot.records,[]);self.assertFalse(p.canvas.find_all())
        self.assertEqual(p.plot.tree.get_children(),());self.assertEqual(self.jobs,[])
    def test_preview_hover_uses_scroll_coordinates_and_zero_points(self):
        p=self.app.waves[0];p.set(*preset('三角'));self.root.update()
        p.plot.zoom.set('4');p.plot.draw();p.plot.scroll_x('moveto',.5)
        self.assertTrue(p.plot.points)
        px,py,index=p.plot.points[len(p.plot.points)//2]
        event=SimpleNamespace(x=px-p.canvas.canvasx(0),y=py)
        p.plot.hover(event);self.assertIn(f'数组[{p.plot.records[index]["address"]}]',p.plot.detail.get())
        p.plot.pick(event);self.assertEqual(p.plot.selected.get(),index)
        self.assertEqual(self.jobs,[])
    def test_large_preview_tracks_sample_edits_and_cleans_traces(self):
        p=self.app.waves[0];source=self.app.begin_form.variables['sourceHz'];before=len(source.trace_info())
        p.plot.open_large();self.root.update();large=p.plot.large_plot
        self.assertEqual(len(source.trace_info()),before+1)
        p.samples.delete('1.0','end');p.samples.insert('1.0','0, 10, 20');self.root.update()
        self.assertEqual(len(large.records),6)
        p.plot.large_window.destroy();self.assertEqual(len(source.trace_info()),before)
        self.assertEqual(self.jobs,[])
    def test_revoking_raw_permission_cancels_even_before_raw_reply(self):
        self.app.live_raw=False;self.app.raw_output.set(False);self.app.raw_permission_changed()
        self.assertEqual(self.jobs[-1][0],'STOP')
    def test_every_main_button_callback_is_wired(self):
        a=self.app;failures=[];self.window.report_callback_exception=lambda *error:failures.append(error)
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        buttons=[w for w in descendants(self.window) if w.winfo_class() in ('TButton','Button')]
        explicit_start={'启动 CH1','启动 CH2','同步启动','独立启动两路','开始持续恒流'}
        with patch.object(console_base.messagebox,'showerror'),patch.object(console_base.simpledialog,'askinteger',return_value=None),patch.object(console_base.filedialog,'askopenfilename',return_value=''),patch.object(console_base.filedialog,'asksaveasfilename',return_value=''):
            for button in buttons:
                a.connected=True;self.initialize();a.load_ok.set(True)
                a.uploaded={1:a.waves[0].get(),2:a.waves[1].get()}
                a.checktree.selection_set('0');a.select_check()
                text=button.cget('text');before=len(self.jobs);button.invoke()
                for _,requests in self.jobs[before:]:
                    if any(r.command=='START' for r in requests):self.assertIn(text,explicit_start)
        self.assertGreater(len(buttons),40);self.assertEqual(failures,[])

class FakePort:
    def __init__(self,fail=None,expire=False,firmware='NNC6521-C6-Manual-1.3',short_run=False,error='simulated error'):
        self.buffer=bytearray();self.commands=[];self.initialized=False;self.raw=False
        self.fail=fail;self.expire=expire;self.firmware=firmware;self.is_open=False
        self.short_run=short_run
        self.error=error
    def open(self):self.is_open=True
    def close(self):self.is_open=False
    def write(self,packet):
        words=packet.decode().split();identifier=int(words[0]);cmd=words[1];args=list(map(int,words[2:]));self.commands.append(cmd)
        r={'id':identifier,'ok':True};events=[]
        if cmd=='HELLO':r.update(protocol=1,firmware=self.firmware,pin_config=self.firmware.endswith('1.6'))
        elif cmd=='PININFO':r.update(pin_config_version=1,pins=PIN_DEFAULTS,boost_enabled=False,initialized=int(self.initialized),raw=int(self.raw))
        elif cmd=='BEGIN':self.initialized=True;self.raw=False
        elif cmd=='RAWARM':self.raw=True
        elif cmd=='START' and self.short_run:
            events.append({'id':0,'event':'stopped','reason':'duration_elapsed','running1':0,'running2':0})
        elif cmd=='END':self.initialized=self.raw=False;events.append({'id':0,'event':'shutdown','reason':'host_end'})
        elif cmd=='INFO':
            if self.expire and self.raw:
                self.initialized=self.raw=False;events.append({'id':0,'event':'shutdown','reason':'duration_elapsed'})
            r.update(initialized=int(self.initialized),raw=int(self.raw),armed=0,en_level=int(self.initialized),reset_level=1,spi_hz=1000000)
        elif cmd=='IRQ':r.update(intb_level=0,rises=0,falls=0,last_edge_us=0)
        elif cmd=='STATUS':r.update(analog=0,lead=0,wave1=0,wave2=0,running1=0,running2=0,applied1=0,applied2=0)
        elif cmd=='READ':r.update(bank=args[0],address=args[1],value=0)
        if self.fail==cmd:r={'id':identifier,'ok':False,'error':self.error}
        for message in events+[r]:self.buffer.extend((json.dumps(message)+'\n').encode())
        return len(packet)
    def read(self,count):
        chunk=self.buffer[:count];del self.buffer[:count]
        if not chunk:time.sleep(.001)
        return bytes(chunk)

class WorkerWorkflow(unittest.TestCase):
    def test_firmware_16_reads_pins_without_enabling_boost(self):
        port=FakePort(firmware='NNC6521-C6-Manual-1.6')
        worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        self.assertIn('PININFO',port.commands)
        for cmd in ('PINSET','BOOST','BEGIN','START','DCSTART'):self.assertNotIn(cmd,port.commands)

    def test_bad_pin_assignment_does_not_host_end(self):
        port=FakePort(firmware='NNC6521-C6-Manual-1.6');worker,events=self.run_worker(port)
        self.wait_for(worker.ready.is_set);worker.submit('begin',[Request('BEGIN',(1,))])
        self.wait_for(lambda:('done','begin') in events)
        port.fail='PINSET';port.error='GPIO assignments must be unique'
        worker.submit('bad pins',[Request('PINSET',(21,18,15,10,7,6,2,21))])
        self.wait_for(lambda:any(k=='error' for k,v in events) and not worker.busy.is_set())
        self.assertTrue(port.initialized);self.assertNotIn('END',port.commands)

    def test_firmware_15_connects_without_starting_output(self):
        port=FakePort(firmware='NNC6521-C6-Manual-1.5')
        worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        self.assertNotIn('START',port.commands);self.assertNotIn('DCSTART',port.commands)

    def test_current_firmware_connects_without_initializing_or_output(self):
        for version in ('1.7','1.8','1.9'):
            with self.subTest(version=version):
                port=FakePort(firmware='NNC6521-C6-Manual-'+version)
                worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
                for cmd in ('BEGIN','START','DCSTART','BOOST'):self.assertNotIn(cmd,port.commands)

    def wait_for(self,predicate):
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if predicate():return
            time.sleep(.01)
        self.fail('worker event timeout')
    def run_worker(self,port):
        events=[];patcher=patch('serial.Serial',return_value=port);patcher.start();self.addCleanup(patcher.stop)
        worker=SerialWorker('SIMULATED',lambda k,v:events.append((k,v)));worker.start()
        def close():worker.close();worker.join(5);self.assertFalse(worker.is_alive())
        self.addCleanup(close);return worker,events
    def test_duplicate_job_rejected_and_stop_interrupts_wait(self):
        port=FakePort();worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        self.assertTrue(worker.submit('script',[Request('BEGIN',(1,)),Request('RAWARM',(30000,0)),Request('WAIT',(4000,)),Request('WRITE',(0,2,1)),Request('END')]))
        self.assertFalse(worker.submit('duplicate',[Request('BEGIN',(1,))]))
        self.wait_for(lambda:'RAWARM' in port.commands);worker.stop_output()
        self.wait_for(lambda:any(k=='cancelled' for k,v in events))
        self.assertNotIn('WRITE',port.commands);self.assertNotIn(('done','script'),events)
        self.assertIn('END',port.commands);self.assertFalse(worker.busy.is_set())
    def test_failed_job_stops_and_allows_recovery(self):
        port=FakePort(fail='WRITE');worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        worker.submit('bad',[Request('WRITE',(0,2,1)),Request('READ',(0,2))])
        self.wait_for(lambda:any(k=='error' for k,v in events) and not worker.busy.is_set())
        self.assertIn('END',port.commands);self.assertNotIn('READ',port.commands)
        self.assertTrue(worker.submit('recover',[Request('BEGIN',(1,))]));self.wait_for(lambda:('done','recover') in events)
    def test_rejected_click_keeps_connection_and_initialization(self):
        port=FakePort();worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        worker.submit('initialize',[Request('BEGIN',(1,))])
        self.wait_for(lambda:('done','initialize') in events and not worker.busy.is_set())
        for command,error in [('CLOCK','Stop output first'),('START','Apply waveform first'),
                              ('WAVE','Wave parameter range'),('WRITE','Open a RAWARM session first'),
                              ('BOARDINFO','Unknown command or argument range/count')]:
            with self.subTest(command=command):
                port.fail=command;port.error=error;events.clear()
                worker.submit('misclick',[Request(command),Request('READ',(0,2))])
                self.wait_for(lambda:any(k=='error' for k,v in events) and not worker.busy.is_set())
                self.assertNotIn('END',port.commands)
                self.assertNotIn('READ',port.commands)
                self.assertNotIn(('done','misclick'),events)
                self.assertTrue(port.initialized);self.assertTrue(worker.ready.is_set())
        port.fail=None;events.clear()
        worker.submit('retry',[Request('READ',(0,2))])
        self.wait_for(lambda:('done','retry') in events)
        self.assertNotIn('END',port.commands)
    def test_partial_raw_script_still_stops_on_rejection(self):
        port=FakePort(fail='MASK',error='Raw output locked: enable bits denied')
        worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        worker.submit('partial',[Request('WRITE',(0,2,1)),Request('MASK',(0,3,1,1)),Request('READ',(0,2))])
        self.wait_for(lambda:any(k=='error' for k,v in events) and not worker.busy.is_set())
        self.assertIn('END',port.commands);self.assertNotIn('READ',port.commands)
    def test_expectation_mismatch_still_stops(self):
        port=FakePort();worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        worker.submit('verify',[Request('READ',(0,2),expect={'value':1})])
        self.wait_for(lambda:any(k=='error' for k,v in events) and not worker.busy.is_set())
        self.assertIn('END',port.commands)
    def test_chip_fault_stops_without_end(self):
        port=FakePort(fail='START',error='Chip fault present')
        worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        worker.submit('fault',[Request('START',(1,100))])
        self.wait_for(lambda:any(k=='error' for k,v in events) and not worker.busy.is_set())
        self.assertIn('STOP',port.commands);self.assertNotIn('END',port.commands)
    def test_protection_cancels_sequence_without_end(self):
        port=FakePort(short_run=True)
        original=port.write
        def write(packet):
            result=original(packet)
            port.buffer=port.buffer.replace(b'"reason": "duration_elapsed"', b'"reason": "lead_off", "protection": true')
            return result
        port.write=write
        worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        worker.submit('protected',[Request('BEGIN',(1,)),Request('START',(1,100)),Request('WRITE',(0,2,1))])
        self.wait_for(lambda:any(k=='error' for k,v in events) and not worker.busy.is_set())
        self.assertNotIn('END',port.commands);self.assertNotIn('WRITE',port.commands)
        self.assertTrue(port.initialized);self.assertTrue(worker.ready.is_set())
    def test_expired_raw_script_never_continues(self):
        port=FakePort(expire=True);worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        worker.submit('expired',[Request('BEGIN',(1,)),Request('RAWARM',(100,0)),Request('WAIT',(1000,)),Request('WRITE',(0,2,1))])
        self.wait_for(lambda:any(k=='error' for k,v in events))
        self.assertNotIn('WRITE',port.commands);self.assertNotIn(('done','expired'),events)
    def test_wrong_firmware_is_not_controlled(self):
        port=FakePort(firmware='unrelated');worker,events=self.run_worker(port);worker.join(5)
        self.assertFalse(worker.ready.is_set());self.assertNotIn('END',port.commands)
        self.assertFalse(worker.submit('ignored',[Request('BEGIN')]))
    def test_short_run_normal_expiry_is_not_an_error(self):
        port=FakePort(short_run=True);worker,events=self.run_worker(port);self.wait_for(worker.ready.is_set)
        worker.submit('short',[Request('BEGIN',(1,)),Request('START',(1,1))]);self.wait_for(lambda:('done','short') in events)
        self.assertFalse(any(k=='error' for k,v in events))
        self.assertTrue(port.initialized)
    def test_info_refresh_and_shutdown_tracking(self):
        port=FakePort();s=Session(port);s.initialized=True
        s.request(Request('INFO'));self.assertFalse(s.initialized)
        s.request(Request('END'));self.assertEqual(s.shutdown_count,1)

if __name__=='__main__':unittest.main(verbosity=2)
