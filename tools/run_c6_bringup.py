"""Legacy runner for archived ESP32C6Bringup_diagnostic.ino only.

The current ESP32C6Bringup uses pc/c6_console.py and the framed Manual protocol.
This runner deliberately rejects that firmware without starting any test.
"""
import argparse,json,time
from datetime import datetime
from pathlib import Path
import serial

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port',required=True)
    p.add_argument('--command',choices=['RUN','DIAG'],default='RUN')
    p.add_argument('--output',type=Path,default=Path('hardware/bringup/2026-11-28-c6'))
    args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    events=[];lines=[];done=None
    s=serial.Serial();s.port=args.port;s.baudrate=115200;s.timeout=.3;s.dtr=False;s.rts=False
    try:
        s.open();time.sleep(1);s.reset_input_buffer();s.write(b'INFO\n');s.flush()
        deadline=time.monotonic()+5;identified=False
        while time.monotonic()<deadline:
            line=s.readline().decode('utf8',errors='replace').strip()
            if not line:continue
            lines.append(line)
            try:e=json.loads(line)
            except ValueError:continue
            events.append(e)
            if e.get('firmware')=='NNC6521-C6-Bringup-1':identified=True;break
        if not identified:raise RuntimeError('Expected bringup firmware did not respond; RUN not sent')
        s.write((args.command+'\n').encode());s.flush();deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            line=s.readline().decode('utf8',errors='replace').strip()
            if not line:continue
            lines.append(line)
            try:e=json.loads(line)
            except ValueError:continue
            events.append(e)
            if 'phase' in e or e.get('ok') is False or e.get('done') or e.get('raw_read') or 'configured_hz' in e:print(json.dumps(e),flush=True)
            if e.get('done'):done=e;break
        if done is None:raise RuntimeError('Test did not complete within 120 seconds')
    finally:
        if s.is_open:s.close()
        (args.output/'serial.log').write_text('\n'.join(lines)+'\n',encoding='utf8')
        report={'timestamp':datetime.now().astimezone().isoformat(),'port':args.port,'command':args.command,'hv_volts_user_reported':31,'output_stimulation_enabled':False,'events':events,'summary':done}
        (args.output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    return 0 if done['failures']==0 else 1

if __name__=='__main__':raise SystemExit(main())
