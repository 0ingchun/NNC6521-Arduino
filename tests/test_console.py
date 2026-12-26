import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'examples/FullControl/pc'))
from protocol import Request, defaults, WAVE_FIELDS, preset, upload_requests, self_test_requests
from transport import Session, ProtocolError


class FakeSerial:
    def __init__(self, chunks): self.chunks=list(chunks); self.written=[]
    def read(self, count): return self.chunks.pop(0) if self.chunks else b''
    def write(self, data): self.written.append(data)


class ConsoleTests(unittest.TestCase):
    def test_presets_and_frame_limits(self):
        for name in ('双相脉冲','正弦','三角','非对称','AM 包络'):
            config,data=preset(name)
            for request in upload_requests(2,config,data): self.assertLessEqual(len(request.encode(0xFFFFFFFF)),256)
        config=defaults(WAVE_FIELDS); config['gain']=16
        with self.assertRaises(ValueError): upload_requests(1,config,[255])
        with self.assertRaises(ValueError): Request('WRITE',(0,2,-1)).encode(1)
        with self.assertRaises(ValueError): Request('END\nSTART').encode(1)

    def test_chunking_events_stale_reply_and_checks(self):
        messages=[b'booting\n{"id":0,"event":"shutdown","reason":"timeout"}\n',
                  b'{"id":99,"ok":true}\n{"id":1,',b'"ok":true,"value":64}\n']
        session=Session(FakeSerial(messages));session.initialized=True
        response=session.request(Request('READ',(1,0x31),{'value':64}))
        self.assertEqual(response['value'],64);self.assertFalse(session.initialized)
        session=Session(FakeSerial([b'{"id":1,"ok":true,"value":0}\n']))
        with self.assertRaises(ProtocolError):session.request(Request('READ',(1,49),{'value':64}))

    def test_errors_timeout_and_oversize(self):
        with self.assertRaises(ProtocolError): Session(FakeSerial([b'{"id":1,"ok":false,"error":"Busy"}\n'])).request(Request('START',(1,500)))
        with self.assertRaises(TimeoutError): Session(FakeSerial([])).request(Request('HELLO'),timeout=.01)
        with self.assertRaises(ProtocolError): Session(FakeSerial([b'x'*4097])).request(Request('HELLO'))

    def test_no_output_in_self_test(self):
        requests=self_test_requests()
        self.assertGreater(len(requests),150)
        self.assertFalse({'START','WRITE','RAWARM'} & {r.command for r in requests})
        for request in requests: request.encode(123)

    def test_complete_pc_to_firmware_self_test(self):
        exe=ROOT/'tests/build/test_fullcontrol.exe'
        if not exe.is_file(): self.skipTest('Run tests/run_host_tests.ps1 first')
        process=subprocess.Popen([str(exe),'--serve'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        class PipeSerial:
            def write(self,data): process.stdin.write(data);process.stdin.flush()
            def read(self,count): return process.stdout.readline()
        try:
            session=Session(PipeSerial())
            self.assertEqual(session.request(Request('HELLO'))['protocol'],1)
            for request in self_test_requests(): session.request(request)
        finally:
            process.stdin.close();process.wait(timeout=5);process.stdout.close()
        self.assertEqual(process.returncode,0)


if __name__=='__main__': unittest.main()
