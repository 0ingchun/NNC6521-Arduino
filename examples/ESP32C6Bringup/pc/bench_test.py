"""Bounded bench sequences. Serial checks and optional camera frames are not analog acceptance."""
import argparse, json, sys, time, threading
from pathlib import Path
from datetime import datetime
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'examples/ESP32C6Bringup/pc'))
import serial
from transport import Session
from protocol import Request, upload_requests, self_test_requests, defaults, WAVE_FIELDS, SUPPORTED_FIRMWARE
from current_test import make_plan

class Camera:
    def __init__(self, mirror=False):
        import cv2
        self.cv2=cv2
        self.mirror=mirror
        self.cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not self.cap.isOpened(): raise RuntimeError('Camera unavailable')
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,1280)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT,720)
        self.frame = None
        self.running = True
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.frame is not None: break
            time.sleep(.05)
        if self.frame is None: raise RuntimeError('No camera frames')
    def loop(self):
        while self.running:
            ok, frame = self.cap.read()
            if ok: self.frame = (time.monotonic(),frame)
    def save(self,path):
        stamp,frame = self.frame
        if time.monotonic()-stamp>2: raise RuntimeError('Stale camera image')
        self.cv2.imwrite(str(path),frame)
        if self.mirror:self.cv2.imwrite(str(path.with_stem(path.stem+'-mirror')),self.cv2.flip(frame,1))
        return str(path.relative_to(ROOT))
    def close(self):
        self.running=False
        self.thread.join(2)
        self.cap.release()

def cases(suite, loaded_channel=1):
    if loaded_channel not in (1,2):
        raise ValueError('Loaded channel must be 1 or 2')
    out=[]
    def add(name, ma=5, change=None, data=None, lead=None, clock=0, start=1, lvd=None):
        p=make_plan(ma,8)
        p['config'].update(change or {})
        if data is not None: p['samples']=data
        # These were computed for the seed DC plan, before changing samples,
        # gain, shifts, offsets or polarity. Do not report them as test targets.
        for key in ('requested_current_ma','nominal_current_ma','gain','nominal_load_voltage_v','channel'):
            p.pop(key, None)
        out.append(dict(name=name,plan=p,lead=lead,clock=clock,start=start,lvd=lvd))
    if suite=='current':
        for ma in (1,2.5,5,10): add('dc_'+str(ma),ma)
        for shift in (1,2,3,8): add('shift_'+str(shift),5,{'positiveShift':shift})
        add('offset_20',2.5,{'positiveOffset':20})
        add('negative_5',5,{'positiveEnabled':0,'negativeEnabled':1})
        add('zero',0)
        for gain,code in ((2,98),(4,49),(8,24),(16,12)):
            add('gain_'+str(gain),5,{'gain':gain},[code])
        add('negative_shift_1',5,{'positiveEnabled':0,'negativeEnabled':1,'negativeShift':1})
        add('negative_offset_20',2.5,{'positiveEnabled':0,'negativeEnabled':1,'negativeOffset':20})
    elif suite=='waves':
        import math
        sine=[round(196*math.sin(math.pi*i/63)) for i in range(64)]
        triangle=[round(196*(1-abs(2*i/63-1))) for i in range(64)]
        for name,data in (('sine',sine),('triangle',triangle)):
            add(name,5,{'negativeEnabled':1,'positiveTicks':625,'negativeTicks':625},data)
        add('asymmetric',5,{'asymmetric':1,'negativeEnabled':1,'positiveTicks':625,'negativeTicks':625},[196]*64+[98]*64)
        add('biphasic',5,{'negativeEnabled':1,'positiveTicks':1000,'negativeTicks':1000,'restTicks':20,'silentTicks':77980})
        add('am',5,{'alternating':1,'alternatingPeriodTicks':2000,'alternatingSilentTicks':100,'positiveTicks':4000},[0,49,98,147,196,147,98,49])
        add('sine_div2',5,{'negativeEnabled':1,'positiveTicks':625,'negativeTicks':625},sine,clock=1)
        add('dual_sync',1,start=3)
        add('dual_independent',1,start=4)
    elif suite=='detection':
        for mode in (0,1,2):
            for ch in (1,2):
                add(f'lod_mode{mode}_ch{ch}',5,{'negativeEnabled':1,'positiveTicks':1000,'negativeTicks':1000,'silentTicks':32000},[0,196],
                    lead=((1<<(ch-1)),160,240,2,2,2,mode,1,1),start=ch)
        for threshold in (4,0): add('lvd_'+str(threshold),1,lvd=(1,threshold,1))
    elif suite=='interrupts':
        for ch in (1,2):
            add(f'wave_irq_ch{ch}',1,{'positiveTicks':2000,'negativeTicks':2000},[0,39,0,39],start=ch)
            out[-1]['wirq']=(ch,1,1,3,2)
    if suite in ('current','waves'):
        for case in out:
            if case['start']==1:case['start']=loaded_channel
    return out

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('suite',choices=['current','waves','detection','idle','interrupts'])
    ap.add_argument('--only',help='Comma-separated case names')
    ap.add_argument('--port',default='COM57')
    ap.add_argument('--loaded-channel',type=int,choices=(1,2),default=1,
                    help='Channel with the 970 ohm dummy load; the other channel must be open')
    ap.add_argument('--camera',action='store_true',help='Record camera 0; optional opencv-python-headless dependency')
    ap.add_argument('--mirror',action='store_true',help='Also save mirrored views; originals always retained')
    ap.add_argument('--run',action='store_true',help='Execute selected suite; default only lists cases')
    args=ap.parse_args()
    selected=[c for c in cases(args.suite,args.loaded_channel) if not args.only or c['name'] in args.only.split(',')]
    if args.only and set(args.only.split(','))-{c['name'] for c in selected}:ap.error('Unknown case name')
    if not args.run:
        print(json.dumps(selected or {'suite':'idle','requests':len(self_test_requests())},indent=2,ensure_ascii=False))
        print(f'Preview only. --run executes with CH{args.loaded_channel}=970 ohm dummy load, CH{3-args.loaded_channel}=open, HV=15V; each output <=8 seconds.')
        return
    print(f'Bench setup: CH{args.loaded_channel}=970 ohm dummy load; CH{3-args.loaded_channel}=open; HV=15V. No supply or meter is read automatically.',flush=True)
    target=Path(__file__).resolve().parent/'logs'/('bench-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    target.mkdir(parents=True,exist_ok=True)
    report={'camera_mirror':args.mirror, 'suite':args.suite,'setup':{'loaded_channel':args.loaded_channel,'load_ohms':970,'open_channel':3-args.loaded_channel,'hv_v':15,'sr_ohms':1},'events':[],'cases':[]}
    camera=Camera(args.mirror) if args.camera else None; port=serial.Serial();port.port=args.port;port.baudrate=115200;port.timeout=.015;port.write_timeout=.5;port.dtr=port.rts=False
    session=None;identified=False;last=0
    def call(cmd,argv=(),expect=None):
        nonlocal last
        if identified and cmd not in ('HELLO','END','HB') and time.monotonic()-last>.2:
            session.request(Request('HB'),timeout=1);last=time.monotonic()
        return session.request(Request(cmd,tuple(argv),expect),timeout=1)
    try:
        port.open();time.sleep(1.8)
        session=Session(port,lambda k,v:report['events'].append({'at':time.monotonic(),'kind':k,'value':v}))
        report['hello']=call('HELLO');assert report['hello']['firmware'] in SUPPORTED_FIRMWARE and report['hello'].get('protocol')==1;identified=True
        call('END');report['initial_image']=camera.save(target/'off.jpg') if camera else None
        if args.suite=='idle':
            for req in self_test_requests():call(req.command,req.args,req.expect)
            report['selftest_requests']=len(self_test_requests())
        for case in selected:
            print('START',case['name'],flush=True);report['cases'].append(case);case['images']=[];case['statuses']=[]
            first_event=len(report['events'])
            try:
                call('END');call('BEGIN',(1000000,2000000,100,20,5));call('CLOCK',(case['clock'],0))
                for ch in ((1,2) if case['start']>2 else (case['start'],)):
                    for req in upload_requests(ch,case['plan']['config'],case['plan']['samples']):call(req.command,req.args)
                if case['lead']:call('LEAD',case['lead'])
                if case['lvd']:
                    call('LVD',case['lvd'])
                    for _ in range(4):
                        time.sleep(.1);case['statuses'].append(call('STATUS'));call('CLEAR',(0,))
                    case['protocol_completed']=True
                    case['note']='Raw threshold response only; output was not started; voltage mapping is unverified.'
                    continue
                if case.get('wirq'):call('WIRQ',case['wirq'])
                call('IRQ',(1,));case['before']=call('STATUS');call('ARM',(1,))
                call('START',(case['start'],8000))
                began=time.monotonic();snap=3
                while time.monotonic()-began<8.4:
                    info=call('INFO')
                    if not info['initialized']:
                        case['shutdown_info']=info;break
                    case['statuses'].append(call('STATUS'))
                    if time.monotonic()-began>=snap:
                        
                        if camera:case['images'].append(camera.save(target/(case['name']+f'-{snap}s.jpg')))
                        snap+=3
                        if case.get('wirq') and snap==6:
                            case['irq_before_clear']=call('IRQ',(0,))
                            call('CLEAR',(2,case['start'],1,1))
                            case['live_clear_status']=call('STATUS')
                    time.sleep(.08)
                case['irq']=call('IRQ',(0,))
                faults=[e['value'] for e in report['events'][first_event:] if e['kind']=='rx' and e['value'].get('fault')]
                if case['lead'] and case['start']!=args.loaded_channel:
                    if not any(e.get('reason')=='lead_off' and e['fault']['lead']&1 for e in faults):
                        raise RuntimeError(f"CH{case['start']} open-load event not observed")
                elif case.get('shutdown_info') or faults:
                    raise RuntimeError('Unexpected shutdown: '+str(faults))
                if case.get('wirq'):
                    wave_key='wave'+str(case['start'])
                    if not any(s[wave_key]&0x30==0x30 for s in case['statuses']):
                        raise RuntimeError('Both waveform address flags were not observed')
                    call('CLEAR',(2,case['start'],1,1));case['after_clear']=call('STATUS')
                    assert case['after_clear']['wave'+str(case['start'])]&8
                    assert not case['after_clear']['wave'+str(case['start'])]&0x30
                    assert case['irq']['rises']>case['irq_before_clear']['rises']
                case['protocol_completed']=True
            except Exception as exc:
                case['error']=str(exc);print('CASE ERROR',exc,flush=True)
            finally:
                call('END');case['final_info']=call('INFO');assert case['final_info']['en_level']==0
                print('END',case['name'],json.dumps({k:v for k,v in case.items() if k not in ('plan','statuses','images')},ensure_ascii=False),flush=True)
                case['fault_events']=[e['value'] for e in report['events'][first_event:] if e['kind']=='rx' and e['value'].get('fault')]
                (target/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
                time.sleep(.5)
        report['completed']=True
    finally:
        try:
            if session and identified:
                call('END');report['final_info']=call('INFO')
                if report['final_info']['en_level']!=0:raise RuntimeError('EN not low')
        except Exception as exc:
            report['shutdown_error']=str(exc)
            print('Shutdown not confirmed; disconnect HV: '+str(exc),flush=True)
        if port.is_open:port.close()
        if camera:camera.close()
        (target/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
        print('REPORT',target/'report.json',flush=True)
    if report.get('shutdown_error') or any(c.get('error') for c in report['cases']):raise SystemExit(1)

if __name__=='__main__':main()
