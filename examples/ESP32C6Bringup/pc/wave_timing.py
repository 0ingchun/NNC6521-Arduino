"""Nominal timing from A/3 pp.9,12,19,26-29; no device I/O."""
import tkinter as tk
from tkinter import ttk

from protocol import WAVE_FIELDS, values


TIMING_KEYS = {
    'asymmetric', 'positiveEnabled', 'negativeEnabled', 'positiveTicks', 'negativeTicks',
    'restTicks', 'silentTicks', 'phaseDelayTicks', 'alternating', 'alternatingPeriodTicks',
    'alternatingSilentTicks', 'dischargeTicks', 'dischargePositive', 'dischargeNegative',
}
TIMING_FIELDS = [field for field in WAVE_FIELDS if field[0] in TIMING_KEYS]


def calculate_timing(config, count, source_hz, divider):
    values(TIMING_FIELDS, config)
    if config['dischargePositive'] and not config['dischargeNegative'] and not config['dischargeTicks']:
        raise ValueError('仅正相放电时 ticks 须为 1–63，0x80 未观测到输出')
    if type(source_hz) is not int or not 1 <= source_hz <= 10000000:
        raise ValueError('源时钟须为 1–10000000 Hz')
    if type(divider) is not int or not 0 <= divider <= 7:
        raise ValueError('分频指数须为 0–7')
    if type(count) is not int or not 1 <= count <= 128:
        raise ValueError('样点数须为 1–128')
    if config['asymmetric'] and count != 128:
        raise ValueError('非对称模式需 128 点（正负各 64 点）')
    if not (config['positiveEnabled'] or config['negativeEnabled']):
        raise ValueError('至少启用一个半周')
    if config['alternating'] and (config['asymmetric'] or not config['positiveEnabled'] or
                                 config['negativeEnabled'] or not config['alternatingPeriodTicks']):
        raise ValueError('AM 需启用正半周、禁用负半周和非对称，交变周期须非零')
    tick_us = 1000000 * (2 ** divider) / source_hz
    points = 64 if config['asymmetric'] else count
    positive = points * config['positiveTicks'] if config['positiveEnabled'] else 0
    negative = points * config['negativeTicks'] if config['negativeEnabled'] else 0
    # Figure 6-3 has ONE interphase rest, followed by ONE interstimulus silent.
    total = positive + negative + config['restTicks'] + config['silentTicks']
    discharge = bool(config['dischargePositive'] or config['dischargeNegative'])
    return dict(
        pclk_hz=source_hz / (2 ** divider), tick_us=tick_us, points=points,
        positive_interval_us=config['positiveTicks'] * tick_us,
        negative_interval_us=config['negativeTicks'] * tick_us,
        positive_us=positive * tick_us, negative_us=negative * tick_us,
        rest_us=config['restTicks'] * tick_us, silent_us=config['silentTicks'] * tick_us,
        phase_us=config['phaseDelayTicks'] * tick_us,
        period_us=total * tick_us, frequency_hz=source_hz / (2 ** divider) / total,
        alternating_us=config['alternatingPeriodTicks'] * tick_us,
        alternating_silent_us=config['alternatingSilentTicks'] * tick_us,
        reference_only=bool(config['alternating'] or discharge or
                            not (config['positiveEnabled'] and config['negativeEnabled'])),
    )


def format_time(us):
    if us >= 1000000: return f'{us / 1000000:.6g} s'
    if us >= 1000: return f'{us / 1000:.6g} ms'
    return f'{us:.6g} µs'


def describe_timing(config, timing, source_hz, divider, duration_ms):
    t = timing
    lines = [f'源时钟 {source_hz:g} Hz ÷ {2 ** divider} → PCLK {t["pclk_hz"]:g} Hz；1 tick = {format_time(t["tick_us"])}']
    phases = []
    for key, label in (('positive', '正半周'), ('negative', '负半周')):
        if config[key + 'Enabled']:
            phases.append(f'{label} {t["points"]} 点 × {format_time(t[key + "_interval_us"])} = {format_time(t[key + "_us"])}')
        else:
            phases.append(f'{label}已禁用（不计入合计）')
    lines.append('；'.join(phases))
    period_label = '分段合计（参考）' if t['reference_only'] else '周期'
    lines.append(f'死区 {format_time(t["rest_us"])}；静默 {format_time(t["silent_us"])}；{period_label} {format_time(t["period_us"])} / {t["frequency_hz"]:.6g} Hz')
    lines.append(f'同步相位延时 {format_time(t["phase_us"])}（不加到周期）；单次输出 {duration_ms} ms')
    if config['alternating']:
        lines.append(f'AM 包络段 {format_time(t["positive_us"])}；交变周期设置 {format_time(t["alternating_us"])}；交变间隔 {format_time(t["alternating_silent_us"])}（载波实际频率待实测）')
    if config['dischargePositive'] or config['dischargeNegative']:
        lines.append(f'放电设置 {config["dischargeTicks"]} ticks，未计入上述合计。')
        if not config['alternating'] and config['positiveEnabled'] and config['negativeEnabled']:
            extra = config['dischargeTicks']
            if config['dischargeNegative']:
                extra = (extra + 64) * (2 if config['dischargePositive'] else 1)
            period = t['period_us'] + extra * t['tick_us']
            lines.append(f'按新片台架经验估算放电增加约 {extra} ticks，含放电约 {format_time(period)} / {1e6/period:.6g} Hz（未自动补偿）')
    if t['reference_only']:
        lines.append('参考合计 = 已启用半周 + 死区 + 静默；单半周/AM/放电的实际重复周期需测量。')
    return '\n'.join(lines)


class TimingView(ttk.LabelFrame):
    """Debounced live view; invalid drafts clear the old result without dialogs."""
    def __init__(self, parent, panel, get_count, title='时间参数（按界面设置计算，非实测）'):
        super().__init__(parent, text=title, padding=(8, 4))
        self.panel, self.get_count = panel, get_count
        self.pending = None
        self.text = tk.StringVar(master=self)
        self.label = ttk.Label(self, textvariable=self.text, justify='left', foreground='#155e75')
        self.label.pack(fill='x')
        self.bind('<Configure>', lambda e: self.label.configure(wraplength=max(300, e.width - 20)))
        watched = [panel.form.variables[k] for k in TIMING_KEYS]
        watched += [panel.app.begin_form.variables['sourceHz'], panel.app.clock_form.variables['divider'], panel.app.duration]
        self.traces = [(var, var.trace_add('write', self.schedule)) for var in watched]
        self.bind('<Destroy>', self.cleanup, add='+')
        self.schedule()

    def cleanup(self, event):
        if event.widget is not self: return
        if self.pending is not None: self.after_cancel(self.pending)
        for var, trace in self.traces: var.trace_remove('write', trace)

    def schedule(self, *_):
        if self.pending is None: self.pending = self.after_idle(self.refresh)

    def refresh(self):
        self.pending = None
        try:
            panel = self.panel
            config = {k: int(panel.form.variables[k].get()) for k in TIMING_KEYS}
            source = int(panel.app.begin_form.variables['sourceHz'].get())
            divider = int(panel.app.clock_form.variables['divider'].get())
            duration = int(panel.app.duration.get())
            if not 1 <= duration <= 30000: raise ValueError('单次输出时长须为 1–30000 ms')
            timing = calculate_timing(config, self.get_count(), source, divider)
            self.text.set(describe_timing(config, timing, source, divider, duration))
        except (ValueError, TypeError, KeyError) as exc:
            self.text.set(f'时间参数暂不可计算：{exc}')
