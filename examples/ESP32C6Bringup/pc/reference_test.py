"""Replay stimulator_nnc6521 waveform writes on the C6 diagnostic bridge.

Uses the upstream noncalibrated branch. BEGIN is still the Arduino bridge's
initialization, not a reproduction of the S3 board's power-up or physical OTP.
Requested current and preview timing are not measurements.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import time

from protocol import Request
from transport import Session

HERE = Path(__file__).resolve().parent
CASE_FILE = HERE / 'profiles' / 'stimulator_reference_cases.json'
CURRENT = {'zero': 0, 'dc1': 1, 'dc5': 5, 'dc5_128': 5, 'dc10': 10,
           'sine': 5, 'triangle': 5, 'asymmetric': 5, 'am': 5}


def load_cases():
    cases = json.loads(CASE_FILE.read_text(encoding='utf-8'))
    for name, writes in cases.items():
        if not writes or writes[0] != [1, 1, 0] or writes[1] != [0, 0x41, 9]:
            raise ValueError(f'{name}: unexpected upstream initialization')
        if writes[-1][0:2] != [1, 1] or writes[-1][2] not in (1, 3, 5, 7, 0x47, 0x87):
            raise ValueError(f'{name}: missing final AWG start')
        for i, (bank, address, value) in enumerate(writes):
            if type(value) is not int or not 0 <= value <= 255:
                raise ValueError('Invalid register byte')
            if bank == 0:
                if (address, value) != (0x41, 9):
                    raise ValueError('Only CH1 analog enable may be written')
            elif bank != 1 or address not in {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13,
                                             0x27, 0x28, 0x29, 0x2a, 0x2b, 0x2c, 0x2d, 0x2e, 0x31}:
                raise ValueError('Register outside CH1 waveform test scope')
            if bank == 1 and address == 1 and value & 1 and i != len(writes)-1:
                raise ValueError('AWG start must be last')
    return cases


def expected_state(writes):
    regs, samples, pointer = {}, {}, 0
    for bank, address, value in writes[:-1]:
        if bank == 1 and address == 3:
            pointer = value
        elif bank == 1 and address == 4:
            samples[pointer] = value
        else:
            regs[(bank, address)] = value
    return regs, samples


def run_case(session, name, writes, seconds, sleep=time.sleep, clock=time.monotonic,
             spi_hz=10000000, read_delay_us=0, analog_order='early', clear_repeat_bit=False,
             analog_enable=0x09, analog_config=None, source_b=None,
             global_enable=False, legacy_timing=False, scale_override=None):
    if spi_hz not in (1000000,10000000) or read_delay_us not in (0,100) or analog_order not in ('early','late'):
        raise ValueError('Unsupported comparison settings')
    if analog_enable not in (0x09,0x1f) or analog_config not in (None,0x14):
        raise ValueError('Unsupported analog comparison')
    if source_b not in (None,0,1): raise ValueError('Invalid Source B')
    if scale_override not in (None,0,1): raise ValueError('Invalid scale comparison')
    writes = [[b,a,analog_enable if (b,a)==(0,0x41) else v] for b,a,v in writes]
    if clear_repeat_bit:
        writes = [[b,a,v & ~0x20 if (b,a)==(1,0) else v] for b,a,v in writes]
    if source_b is not None:
        writes = [[b,a,(v & ~8)|(source_b<<3) if (b,a)==(1,0) else v] for b,a,v in writes]
    if legacy_timing:
        writes = [[b,a,({10:0x20,11:0x4e,12:0x20,13:0x4e}.get(a,v) if b==1 else v)] for b,a,v in writes]
    result = {'case': name, 'requested_ma': CURRENT.get(name), 'seconds': seconds,
              'completed': False, 'analog_measurement': None, 'spi_hz':spi_hz,
              'read_delay_us':read_delay_us, 'analog_order':analog_order,
              'clear_repeat_bit':clear_repeat_bit,
              'analog_enable':analog_enable,'analog_config':analog_config,
              'source_b':source_b,'global_enable':global_enable,'legacy_timing':legacy_timing,
              'scale_override':scale_override}
    last_hb = 0
    expected_shutdown = None
    raw_started = None

    def call(command, args=()):
        nonlocal last_hb
        if command not in ('END', 'HB') and clock()-last_hb >= .2:
            session.request(Request('HB'), timeout=1); last_hb = clock()
        reply = session.request(Request(command, args), timeout=1)
        if command == 'HB': last_hb = clock()
        if expected_shutdown is not None and command != 'END' and session.shutdown_count != expected_shutdown:
            raise RuntimeError('Unexpected shutdown: '+str(session.last_shutdown_reason))
        return reply

    def check(bank, address, value, mask=255):
        actual = call('READ', (bank, address))['value']
        if actual & mask != value & mask:
            raise RuntimeError(f'Readback {bank}:{address:02X}: {actual:02X} != {value:02X}')
        return actual

    try:
        call('END')
        call('BEGIN', (spi_hz, 2000000, read_delay_us, 20, 5))
        result['initial_registers'] = {
            f'{a:02X}': call('READ', (0, a))['value'] for a in (1, 2, 3, 0x40, 0x41, 0x42, 0x46)}
        result['initial_scales']={f'W{a:02X}':call('READ',(1,a))['value'] for a in (0x22,0x24)}
        for b, a, v in ((0,3,0),(0,0x41,0),(0,0x42,0),(1,1,0),(1,0x41,0)):
            check(b,a,v)
        call('ARM', (1,)); call('RAWARM', (30000,1))
        raw_started = clock()
        expected_shutdown = session.shutdown_count
        check(0,3,0); check(0,0x42,0); check(1,0x41,6)
        check(0,0x46,0)
        if analog_config is not None:
            call('WRITE',(0,0x46,analog_config)); check(0,0x46,analog_config)
        if scale_override is not None:
            for a in (0x22,0x24):
                call('WRITE',(1,a,scale_override));check(1,a,scale_override)
        for bank, address, value in writes[:-1]:
            if analog_order=='late' and (bank,address)==(0,0x41):
                continue
            call('WRITE', (bank,address,value))
        regs, samples = expected_state(writes)
        if analog_order=='late': regs[(0,0x41)]=0
        for (bank,address), value in regs.items():
            # W28 bits1/2 are event-clear/status bits, not ordinary stored bits.
            check(bank,address,value,0xF9 if bank==1 and address==0x28 else 255)
        for index, value in sorted(samples.items(), reverse=True):
            call('WRITE', (1,3,index))
            check(1,4,value)
        if samples:
            # Restore the original source's final RAM address pointer.
            call('WRITE', (1,3,max(samples)))
        result['ram_verified'] = len(samples)
        check(0,0x42,0); check(1,0x41,6); check(0,3,0)
        # Reserve both the requested measurement interval and cleanup margin.
        result['setup_seconds'] = clock()-raw_started
        if result['setup_seconds'] + seconds + 2 > 30:
            raise RuntimeError('Upload too slow for 30s firmware limit; no AWG start sent')
        if analog_order=='late':
            call('WRITE',(0,0x41,analog_enable)); check(0,0x41,analog_enable)
        call('WRITE', tuple(writes[-1]))
        check(1,1,writes[-1][2])
        if global_enable:
            check(0,0x42,0); check(1,0x41,6)
            call('WRITE',(0,3,1)); check(0,3,1); check(0,0x42,0)
        result['running_registers'] = {
            f'W{a:02X}':call('READ',(1,a))['value'] for a in (0,1,2,10,11,12,13,0x22,0x24,0x31)}
        result['running_registers']['G03'] = check(0,3,int(global_enable))
        result['running_registers']['G41'] = check(0,0x41,analog_enable)
        result['running_registers']['G46'] = check(0,0x46,analog_config or 0)
        print(f'OUTPUT ON [{name}] {seconds:g}s | SPI={spi_hz}, readDelay={read_delay_us}, analog={analog_order} | {result["running_registers"]}',flush=True)
        deadline = clock()+seconds
        while clock()<deadline:
            call('HB')
            if call('READ',(0,0x53))['value'] & 1:
                raise RuntimeError('Low-voltage status asserted')
            sleep(min(.15,max(0,deadline-clock())))
        result['completed'] = True
    except KeyboardInterrupt:
        result['interrupted'] = True
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        try:
            session.request(Request('END'),timeout=1)
            info=session.request(Request('INFO'),timeout=1)
            result['final_info']=info
            if info.get('en_level') != 0:
                raise RuntimeError('EN not low')
        except Exception as exc:
            result['shutdown_error']=str(exc)
            print('STOP NOT CONFIRMED: disconnect HV',flush=True)
        print(f'OUTPUT OFF [{name}] completed={result["completed"]} error={result.get("error")}',flush=True)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    cases=load_cases()
    parser.add_argument('--case',choices=['all',*cases],default='all')
    parser.add_argument('--seconds',type=float,default=10)
    parser.add_argument('--gap',type=float,default=3)
    parser.add_argument('--port',default='COM57')
    parser.add_argument('--dry-run',action='store_true')
    parser.add_argument('--spi-hz',type=int,choices=(1000000,10000000),default=10000000)
    parser.add_argument('--read-delay-us',type=int,choices=(0,100),default=0)
    parser.add_argument('--analog-order',choices=('early','late'),default='early')
    parser.add_argument('--clear-repeat-bit',action='store_true',help='Comparison: clear W00 bit5 only; continuous output is not guaranteed')
    parser.add_argument('--analog-enable',type=lambda s:int(s,0),choices=(9,31),default=9,help='G41: 0x09 baseline, 0x1f comparison')
    parser.add_argument('--analog-config',type=lambda s:int(s,0),choices=(20,),default=None,help='Optional G46=0x14 comparison; default leaves reset value 0')
    parser.add_argument('--source-b',type=int,choices=(0,1),default=None,help='Override only W00 bit3')
    parser.add_argument('--global-enable',action='store_true',help='Set G03=1 after local start; CH2 analog stage stays off')
    parser.add_argument('--legacy-timing',action='store_true',help='Both point intervals become 20000 ticks, matching the earlier diagnostic')
    parser.add_argument('--scale-override',type=int,choices=(0,1),default=None,help='Override W22/W24 only; default preserves hardware reset values')
    args=parser.parse_args(argv)
    if not 0.1<=args.seconds<=10 or not 0<=args.gap<=30:
        parser.error('seconds must be 0.1..10; gap must be 0..30')
    selected=cases if args.case=='all' else {args.case:cases[args.case]}
    print('CH1 S0-S1, 970 ohm dummy load, declared HV=15V. No instrument acquisition.')
    print(f'Upstream noncalibrated waveform writes; SPI={args.spi_hz}; readDelay={args.read_delay_us}; analog={args.analog_order}; Arduino BEGIN retained.')
    print('Preloaded/asymmetric/AM modes are experiments, not verified working waveforms.')
    print(f'Analog: G41=0x{args.analog_enable:02X}, G46=0x{(args.analog_config or 0):02X}')
    print(f'SourceB override={args.source_b}; globalEnable={args.global_enable}; legacyTiming={args.legacy_timing}')
    print(f'Scale W22/W24 override={args.scale_override} (None: preserve reset values)')
    if args.clear_repeat_bit:
        print('COMPARISON: W00 bit5 cleared; 10s session does not guarantee a continuous waveform.')
    for name,writes in selected.items():
        _,samples=expected_state(writes)
        amplitude = f'{CURRENT[name]}mA requested' if name in CURRENT else 'preloaded gain x1, amplitude unknown'
        print(f'{name}: {len(samples)} samples; {len(writes)} writes; {amplitude}; {args.seconds:g}s')
    if args.dry_run:
        print('DRY RUN: serial not opened'); return 0
    import serial
    result={'source_commit':'fc211d2130064b1cdc5a91d96680528369259837',
            'calibration':'disabled upstream branch; physical OTP not read',
            'initialization':'Arduino BEGIN retained',
            'comparison_settings':{'spi_hz':args.spi_hz,'read_delay_us':args.read_delay_us,'analog_order':args.analog_order,'clear_repeat_bit':args.clear_repeat_bit,'analog_enable':args.analog_enable,'analog_config':args.analog_config,'source_b':args.source_b,'global_enable':args.global_enable,'legacy_timing':args.legacy_timing,'scale_override':args.scale_override},
            'results':[],'events':[]}
    logfile=HERE/'logs'/('reference-test-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json')
    logfile.parent.mkdir(exist_ok=True)
    port=serial.Serial(); port.port=args.port; port.baudrate=115200
    port.timeout=.01; port.write_timeout=.5; port.dtr=port.rts=False
    session=None; identified=False
    try:
        port.open(); time.sleep(1.8)
        session=Session(port,lambda k,v:result['events'].append({'time':time.time(),'kind':k,'value':v}))
        hello=session.request(Request('HELLO'),timeout=2)
        if hello.get('firmware') not in ('NNC6521-C6-Manual-1.1','NNC6521-C6-Manual-1.2','NNC6521-C6-Manual-1.3') or hello.get('protocol')!=1:
            raise RuntimeError('Firmware mismatch')
        identified=True
        for name,writes in selected.items():
            print(f'PREPARING [{name}]',flush=True)
            item=run_case(session,name,writes,args.seconds,spi_hz=args.spi_hz,
                          read_delay_us=args.read_delay_us,analog_order=args.analog_order,
                          clear_repeat_bit=args.clear_repeat_bit,
                          analog_enable=args.analog_enable,analog_config=args.analog_config,
                          source_b=args.source_b,global_enable=args.global_enable,legacy_timing=args.legacy_timing,
                          scale_override=args.scale_override)
            result['results'].append(item)
            logfile.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            if not item['completed'] or item.get('shutdown_error'):
                raise RuntimeError(f'{name} did not complete safely; remaining cases skipped')
            time.sleep(args.gap)
    except KeyboardInterrupt:
        result['interrupted']=True
    except Exception as exc:
        result['error']=f'{type(exc).__name__}: {exc}'; print(result['error'],flush=True)
    finally:
        if session and identified:
            try:
                session.request(Request('END'),timeout=1)
                result['final_info']=session.request(Request('INFO'),timeout=1)
                if result['final_info'].get('en_level')!=0: raise RuntimeError('EN not low')
            except Exception as exc:
                result['shutdown_error']=str(exc); print('STOP NOT CONFIRMED: disconnect HV',flush=True)
        if port.is_open: port.close()
        logfile.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print('LOG '+str(logfile),flush=True)
    return 0 if not any(result.get(k) for k in ('error','interrupted','shutdown_error')) else 1


if __name__=='__main__':
    raise SystemExit(main())
