"""Bounded CH1 nominal-current diagnostic, with register checks and final END."""
import argparse
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import time

from protocol import Request, defaults, WAVE_FIELDS, upload_requests, validate_wave, SUPPORTED_FIRMWARE
from transport import Session

GAIN_REGISTER = {1: 0x40, 2: 0x30, 4: 0x20, 8: 0x10, 16: 0x00}


def make_plan(current_ma, seconds=10, load_ohms=970):
    current, duration, load = map(lambda v: Decimal(str(v)), (current_ma, seconds, load_ohms))
    for label, value in [('电流', current), ('时长', duration), ('负载', load)]:
        if not value.is_finite():
            raise ValueError(label + '必须是有限数值')
    if not 0 <= current <= 100:
        raise ValueError('标称电流范围0–100mA；芯片手册规定1–100mA，低于1mA仅用于诊断')
    if not Decimal('.1') <= duration <= 30:
        raise ValueError('输出时长范围0.1–30秒')
    if load <= 0:
        raise ValueError('负载电阻必须大于0Ω')
    # Use the finest available current step, never an out-of-range 8-bit code.
    for gain in GAIN_REGISTER:
        step = Decimal('.0255') * gain
        code = int((current / step).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        nominal = Decimal(code) * step
        if code <= 255 and nominal <= 100:
            break
    else:
        raise ValueError('目标电流无法在100mA标称上限内表示')
    config = defaults(WAVE_FIELDS)
    config.update(negativeEnabled=0, positiveTicks=20000, negativeTicks=20000,
                  restTicks=0, silentTicks=0, gain=gain, maxCurrentMicroamps=100000)
    validate_wave(config, [code])
    return dict(channel=1, requested_current_ma=float(current), nominal_current_ma=float(nominal),
                samples=[code], gain=gain, config=config,
                duration_ms=int((duration*1000).quantize(Decimal('1'), rounding=ROUND_HALF_UP)),
                declared_load_ohms=float(load), nominal_load_voltage_v=float(nominal*load/1000))


def make_staircase_plan(seconds=10, load_ohms=970):
    plan = make_plan('1.02', seconds, load_ohms)
    plan.update(waveform='staircase', samples=[0, 10, 20, 40],
                nominal_step_ms=10, nominal_period_ms=40)
    plan['step_nominal_ma'] = [0, .255, .510, 1.020]
    plan['step_nominal_v'] = [float(Decimal(str(i))*Decimal(str(load_ohms))/1000)
                              for i in plan['step_nominal_ma']]
    validate_wave(plan['config'], plan['samples'])
    return plan


def execute(plan, port_name, log_path, serial_factory=None, session_factory=Session):
    if serial_factory is None:
        import serial
        serial_factory = serial.Serial
    result = dict(plan=plan, port=port_name, completed=False, analog_measurement=None, events=[])
    port = None
    session = None
    identified = False
    last_hb = 0

    def emit(kind, value):
        result['events'].append(dict(time=time.time(), kind=kind, value=value))

    def call(command, args=()):
        nonlocal last_hb
        if identified and command not in ('HB', 'HELLO', 'END') and time.monotonic()-last_hb > .2:
            session.request(Request('HB'), timeout=1)
            last_hb = time.monotonic()
        return session.request(Request(command, args), timeout=1)

    def expect_register(bank, address, expected, mask=255):
        actual = call('READ', (bank, address))['value']
        if actual & mask != expected:
            raise RuntimeError(f'寄存器不符 {bank}:{address:02X}: {actual} != {expected}')

    try:
        port = serial_factory()
        port.port = port_name
        port.baudrate = 115200
        port.timeout = .03
        port.write_timeout = .5
        port.dtr = port.rts = False
        port.open()
        time.sleep(1.8)
        session = session_factory(port, emit)
        result['hello'] = call('HELLO')
        if result['hello'].get('firmware') not in SUPPORTED_FIRMWARE or result['hello'].get('protocol') != 1:
            raise RuntimeError('固件版本不匹配，未启动输出')
        identified = True
        call('END')
        call('BEGIN', (1000000, 2000000, 100, 20, 5))
        for bank, address, mask in ((0,3,1), (0,0x41,8), (0,0x42,8), (1,1,1), (1,0x41,1)):
            expect_register(bank, address, 0, mask)
        for request in upload_requests(1, plan['config'], plan['samples']):
            call(request.command, request.args)
        unity = 0x80 if result['hello']['firmware'] in ('NNC6521-C6-Manual-1.8','NNC6521-C6-Manual-1.9') else 1
        expected = {0:0x48, 1:6, 2:len(plan['samples']), 5:0, 6:0, 7:0, 8:0, 9:0,
                    10:0x20, 11:0x4E, 12:0x20, 13:0x4E,
                    0x20:0, 0x21:0, 0x22:unity, 0x23:0, 0x24:unity, 0x25:0,
                    0x26:0, 0x2B:0, 0x2C:0, 0x2D:0, 0x2E:0, 0x31:GAIN_REGISTER[plan['gain']]}
        for address, value in expected.items():
            expect_register(1, address, value)
        result['before_status'] = call('STATUS')
        baseline_shutdown = session.shutdown_count
        call('ARM', (1,))
        result['start'] = call('START', (1, plan['duration_ms']))
        print(f"已启动CH1：码值{plan['samples']} ×{plan['gain']}，标称峰值{plan['nominal_current_ma']:g}mA，"
              f"{plan['duration_ms']/1000:g}秒；Ctrl+C提前停止。", flush=True)
        deadline = time.monotonic() + plan['duration_ms']/1000 + .3
        while time.monotonic() < deadline:
            call('STATUS')
            if session.shutdown_count != baseline_shutdown:
                raise RuntimeError('意外关闭：'+str(session.last_shutdown_reason))
            time.sleep(.1)
        result['after_status'] = call('STATUS')
        if any(result['after_status'].get(k) != 0 for k in ('running1', 'running2')):
            raise RuntimeError('输出未按时停止')
        if not any(e['kind']=='rx' and isinstance(e['value'], dict) and
                   e['value'].get('event')=='stopped' and e['value'].get('reason')=='duration_elapsed'
                   for e in result['events']):
            raise RuntimeError('未收到定时停止确认')
        result['completed'] = True
    except KeyboardInterrupt:
        result['interrupted'] = True
        print('收到Ctrl+C，正在关闭输出。', flush=True)
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
        print(result['error'], flush=True)
    finally:
        if session and identified:
            try:
                call('END')
                result['final_info'] = call('INFO')
                if result['final_info'].get('en_level') != 0:
                    raise RuntimeError('未确认EN拉低')
                print('END完成，EN已拉低。', flush=True)
            except Exception as exc:
                result['shutdown_error'] = str(exc)
                print('未确认关闭输出，请断开HV：'+str(exc), flush=True)
        if port and port.is_open:
            port.close()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        print('日志：'+str(log_path), flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description='CH1单正相恒定码值或阶梯波测试：电阻假负载，设定值不代表实测电流。')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--current-ma', help='标称恒定电流0–100mA；自动选择×1/2/4/8/16倍率')
    mode.add_argument('--staircase', action='store_true', help='0/10/20/40码循环阶梯波，固定×1，每级标称10ms')
    parser.add_argument('--seconds', default='10', help='输出时长0.1–30秒，默认10秒')
    parser.add_argument('--port', default='COM57', help='串口，默认COM57；先退出上位机')
    parser.add_argument('--load-ohms', default='970', help='实测负载阻值，仅用于计算预期电压，默认970Ω')
    parser.add_argument('--dry-run', action='store_true', help='只显示配置，不打开串口、不输出')
    args = parser.parse_args(argv)
    try:
        plan = (make_staircase_plan(args.seconds, args.load_ohms) if args.staircase else
                make_plan(args.current_ma, args.seconds, args.load_ohms))
    except (ValueError, ArithmeticError) as exc:
        parser.error(str(exc))
    if args.staircase:
        print(f"CH1 | 0→10→20→40→0 循环，固定×1，每级10ms、周期40ms（按2MHz计算） | {plan['duration_ms']/1000:g}秒")
        print(f"负载{plan['declared_load_ohms']:g}Ω；以下均为标称值，非实测：")
        for index, (code, ma, voltage) in enumerate(zip(plan['samples'],plan['step_nominal_ma'],plan['step_nominal_v'])):
            print(f"  {index*10}–{(index+1)*10}ms：码值{code:2d}，{ma:g}mA，预期{voltage:g}V")
        print('低电流阶梯仅用于判断幅值是否随码值变化，不是低于1mA的精度验收；零码不等同END。')
    else:
        print(f"CH1 | 请求{plan['requested_current_ma']:g}mA → 码值{plan['samples'][0]} ×{plan['gain']} → "
              f"标称{plan['nominal_current_ma']:g}mA | {plan['duration_ms']/1000:g}秒")
        print(f"负载{plan['declared_load_ohms']:g}Ω，预期差分电压{plan['nominal_load_voltage_v']:g}V（非实测）。")
    print('所需负载电压未包含芯片自身压降；需与实际HV匹配，软件不控制或测量HV。')
    print('固件1.2修复不缩放时误写零的问题；电流尚未校准，此脚本没有电流反馈或硬件限流。')
    if plan['nominal_current_ma'] < 1:
        print('低于1mA属于诊断范围，不保证手册规定的电流性能；0mA是零码测试，不等同END关闭。')
    if args.dry_run:
        print('仅预览：没有打开串口或启动输出。')
        return 0
    log_path = Path(__file__).resolve().parent/'logs'/('current-test-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json')
    result = execute(plan, args.port, log_path)
    if result.get('shutdown_error') or result.get('error'):
        return 1
    if result.get('interrupted'):
        return 130
    return 0 if result['completed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
