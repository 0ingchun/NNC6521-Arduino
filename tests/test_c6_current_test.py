"""Offline checks for nominal-current CLI and output cleanup paths."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'examples/ESP32C6Bringup/pc'))
import current_test as ct


class CurrentTests(unittest.TestCase):
    def test_quantization(self):
        for requested, code, nominal in [(0,0,0), (1,39,.9945), (1.02,40,1.02),
                                          (2.5,98,2.499), (5,196,4.998)]:
            plan = ct.make_plan(requested)
            self.assertEqual(plan['samples'], [code])
            self.assertAlmostEqual(plan['nominal_current_ma'], nominal)
            self.assertAlmostEqual(plan['nominal_load_voltage_v'], nominal*.970)
            self.assertEqual(plan['config']['gain'], 1)

    def test_bad_inputs(self):
        for current in ['NaN','inf', '-.1', '100.01']:
            with self.assertRaises(ValueError): ct.make_plan(current)
        for seconds in ['NaN','0','30.01']:
            with self.assertRaises(ValueError): ct.make_plan(1, seconds)
        for load in ['inf', 0, -1]:
            with self.assertRaises(ValueError): ct.make_plan(1, 10, load)

    def test_dry_run_never_executes(self):
        with patch.object(ct, 'execute') as execute, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ct.main(['--current-ma','2.5','--dry-run']), 0)
            execute.assert_not_called()

    def test_auto_gain_and_hardware_limit(self):
        for current, gain, code, nominal in [(6.51,1,255,6.5025), (10,2,196,9.996),
                                            (15,4,147,14.994), (30,8,147,29.988),
                                            (100,16,245,99.96)]:
            plan = ct.make_plan(current)
            self.assertEqual((plan['gain'],plan['samples']), (gain,[code]))
            self.assertAlmostEqual(plan['nominal_current_ma'], nominal)
            self.assertEqual(plan['config']['maxCurrentMicroamps'], 100000)
        # Include gain transitions, where a rounded code could otherwise overflow.
        for current in ('6.51525','13.0305','26.061','52.122','99.999'):
            plan = ct.make_plan(current)
            self.assertLessEqual(plan['samples'][0],255)
            self.assertLessEqual(plan['nominal_current_ma'],100)

    def test_staircase_levels_and_timing(self):
        plan = ct.make_staircase_plan()
        self.assertEqual(plan['samples'], [0,10,20,40])
        self.assertEqual(plan['gain'], 1)
        self.assertEqual(plan['step_nominal_v'], [0,.24735,.4947,.9894])
        self.assertEqual(plan['config']['positiveTicks'], 20000)
        self.assertEqual(plan['config']['negativeEnabled'], 0)
        self.assertEqual(plan['config']['silentTicks'], 0)
        self.assertEqual(plan['config']['restTicks'], 0)

    def test_staircase_preview_and_mode_conflict(self):
        with patch.object(ct, 'execute') as execute, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ct.main(['--staircase','--dry-run']), 0)
            execute.assert_not_called()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            ct.main(['--staircase','--current-ma','5'])
        self.assertEqual(exc.exception.code, 2)

    def simulate(self, failure=None, current=2.5, staircase=False, firmware='NNC6521-C6-Manual-1.3'):
        now = [0.0]
        commands = []
        plan = ct.make_staircase_plan(.1) if staircase else ct.make_plan(current, .1)
        class Port:
            is_open = False
            def open(self): self.is_open = True
            def close(self): self.is_open = False
        port = Port()
        class Session:
            shutdown_count = 0
            last_shutdown_reason = None
            configured = False
            began = False
            stopped = False
            gain = 1
            points = 1
            def __init__(self, port, emit): self.emit = emit
            def request(self, request, timeout=1):
                cmd = request.command
                commands.append(request)
                if cmd == 'HELLO': return dict(firmware=firmware, protocol=1)
                if cmd == 'APPLY':
                    self.configured = True
                    self.points = request.args[1]
                if cmd == 'WAVE': self.gain = request.args[14]
                if cmd == 'READ':
                    bank, addr = request.args
                    value = 0
                    if self.configured and bank == 1:
                        unity=0x80 if firmware in ('NNC6521-C6-Manual-1.8','NNC6521-C6-Manual-1.9') else 1
                        value = {0:0x48,1:6,2:1,10:0x20,11:0x4E,12:0x20,13:0x4E,0x22:unity,0x24:unity,0x31:0x40}.get(addr,0)
                        if addr == 0x31: value = {1:64,2:48,4:32,8:16,16:0}[self.gain]
                        if addr == 2: value = 1 if failure == 'points' else self.points
                        if failure == 'readback' and addr == 0x31: value = 0
                    return dict(value=value)
                if cmd == 'START':
                    self.began = True
                    self.until = now[0] + request.args[1]/1000
                if cmd == 'STATUS':
                    if self.began and failure == 'interrupt': raise KeyboardInterrupt()
                    if self.began and failure == 'timeout': raise TimeoutError('test timeout')
                    if self.began and not self.stopped and now[0] >= self.until:
                        self.stopped = True
                        self.emit('rx', dict(event='stopped', reason='duration_elapsed'))
                    return dict(running1=int(self.began and not self.stopped), running2=0)
                if cmd == 'INFO': return dict(en_level=1 if failure == 'end' else 0)
                return dict(ok=True)
        def sleep(seconds): now[0] += seconds
        with tempfile.TemporaryDirectory() as directory, patch.object(ct.time,'sleep',sleep), \
             patch.object(ct.time,'monotonic',lambda: now[0]), contextlib.redirect_stdout(io.StringIO()):
            log = Path(directory)/'test.json'
            result = ct.execute(plan, 'FAKE', log, lambda: port, Session)
            self.assertEqual(json.loads(log.read_text(encoding='utf-8')), result)
        self.assertFalse(port.is_open)
        self.assertEqual(commands[-2].command, 'END')
        self.assertEqual(commands[-1].command, 'INFO')
        return result, commands

    def test_success_sends_requested_code_and_duration(self):
        result, commands = self.simulate()
        self.assertTrue(result['completed'])
        self.assertIn(('DATA',(1,0,98)), [(r.command,r.args) for r in commands])
        self.assertIn(('START',(1,100)), [(r.command,r.args) for r in commands])

    def test_new_firmware_unity_readback_uses_80(self):
        for version in ('1.7','1.8','1.9'):
            result,_=self.simulate(firmware='NNC6521-C6-Manual-'+version)
            self.assertTrue(result['completed'])

    def test_register_mismatch_never_arms(self):
        result, commands = self.simulate('readback')
        self.assertIn('error', result)
        self.assertFalse(any(r.command in ('ARM','START') for r in commands))

    def test_staircase_upload_and_point_readback(self):
        result, commands = self.simulate(staircase=True)
        self.assertTrue(result['completed'])
        self.assertIn(('DATA',(1,0,0,10,20,40)), [(r.command,r.args) for r in commands])
        self.assertIn(('APPLY',(1,4)), [(r.command,r.args) for r in commands])
        result, commands = self.simulate(staircase=True, failure='points')
        self.assertIn('error', result)
        self.assertFalse(any(r.command in ('ARM','START') for r in commands))

    def test_high_current_upload_and_gain_readback(self):
        for current, gain, code in [(15,4,147),(30,8,147),(100,16,245)]:
            result, commands = self.simulate(current=current)
            self.assertTrue(result['completed'])
            self.assertIn(('DATA',(1,0,code)), [(r.command,r.args) for r in commands])
            self.assertEqual(next(r for r in commands if r.command=='WAVE').args[14], gain)

    def test_interrupt_closes_output(self):
        result, _ = self.simulate('interrupt')
        self.assertTrue(result['interrupted'])
        self.assertEqual(result['final_info']['en_level'], 0)

    def test_timeout_closes_output(self):
        result, _ = self.simulate('timeout')
        self.assertIn('TimeoutError', result['error'])
        self.assertEqual(result['final_info']['en_level'], 0)

    def test_failed_shutdown_not_reported_as_confirmed(self):
        result, _ = self.simulate('end')
        self.assertIn('shutdown_error', result)


if __name__ == '__main__':
    unittest.main()
