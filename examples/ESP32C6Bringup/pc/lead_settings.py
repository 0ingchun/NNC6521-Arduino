"""Lead-off setup and nominal estimates; no implicit VDAC calibration."""
import math
import tkinter as tk
from tkinter import ttk

from protocol import LEAD_FIELDS, Request, values, validate_wave


DEFAULTS = dict(sr1=1.0, sr2=1.0, lsb1=None, lsb2=None, offset1=0.0,
                offset2=0.0, dynamic=False, track_vdac=False, ratio=20.0,
                shared='min')


def settings_checked(data):
    if not isinstance(data, dict):
        raise ValueError('SR / 动态阈值设置必须是对象')
    result = dict(DEFAULTS)
    result.update(data)
    for key in ('dynamic', 'track_vdac'):
        if type(result[key]) is not bool:
            raise ValueError(f'{key} 必须为布尔值')
    for key in ('sr1', 'sr2', 'lsb1', 'lsb2', 'offset1', 'offset2', 'ratio'):
        value = result[key]
        if key.startswith('lsb') and value in (None, ''):
            result[key] = None
            continue
        if isinstance(value, bool):
            raise ValueError(f'{key} 必须是有限数值')
        try:
            value = float(value)
        except (ValueError, TypeError):
            raise ValueError(f'{key} 必须是有限数值') from None
        if not math.isfinite(value):
            raise ValueError(f'{key} 必须是有限数值')
        if value > 1e6:
            raise ValueError(f'{key} 超出计算输入范围（最大 1000000）')
        if key.startswith(('sr', 'lsb')) and value <= 0:
            raise ValueError('SR 阻值和 VDAC 每码电压必须大于 0')
        if key.startswith('offset') and value < 0:
            raise ValueError('VDAC 零码电压不能小于 0')
        if key == 'ratio' and not 0 < value < 100:
            raise ValueError('模拟门槛比例必须大于 0 且小于 100%')
        result[key] = value
    if result['shared'] not in ('max', 'min', 'ch1', 'ch2'):
        raise ValueError('未知共享数字阈值来源')
    return {key: result[key] for key in DEFAULTS}


def peak_ua(wave):
    config, samples = wave
    validate_wave(config, samples)
    effective = []
    for phase, offset in (('positive', 0), ('negative', 64)):
        if config[phase + 'Enabled']:
            part = samples[offset:offset+64] if config['asymmetric'] else samples
            effective.extend((v >> config[phase+'Shift']) + config[phase+'Offset'] for v in part)
    return max(effective, default=0) * config['gain'] * 25.5


def threshold_ua(code, sr, lsb_mv, offset_mv=0):
    if lsb_mv is None:
        return None
    # mV / ohms gives mA. The detector amplifier gain is nominally 18.
    return (offset_mv + code * lsb_mv) * 1000 / (18 * sr)


def calculate(lead, settings, waves, start_mask=None, calibrated_peaks=None):
    """Return a new configuration and per-channel estimates; never touch hardware."""
    values(LEAD_FIELDS, lead)
    cfg = dict(lead)
    s = settings_checked(settings)
    if start_mask is not None:
        cfg['mask'] &= start_mask
    channels = [ch for ch in (1, 2) if cfg['mask'] & (1 << (ch-1))]
    peaks = {}
    for ch in channels:
        if ch in waves:
            peaks[ch] = (calibrated_peaks or {}).get(ch, peak_ua(waves[ch]))
        elif s['dynamic']:
            raise ValueError(f'CH{ch} 缺少已上传波形，无法计算动态阈值')
    if s['dynamic']:
        if cfg['mode'] == 2:
            raise ValueError('低检测仅支持手动低阈值，请关闭动态阈值')
        if not channels:
            raise ValueError('动态检测未选中本次通道；请设置检测通道掩码，或关闭动态阈值')
        if any(peaks[ch] <= 0 for ch in channels):
            raise ValueError('零电流波形不能用于动态脱落检测；请关闭动态阈值或修改波形')
        if s['shared'].startswith('ch'):
            ch = int(s['shared'][-1])
            if ch not in channels:
                raise ValueError('共享数字阈值来源通道未参与本次检测')
            reference = peaks[ch]
        else:
            reference = (max if s['shared'] == 'max' else min)(peaks.values())
        code = math.floor(32 * reference / 1000)
        if not 1 <= code <= 4095:
            raise ValueError('动态数字阈值取整后超出 1..4095，不能表示该峰值；请使用手动设置')
        cfg['threshold'] = code
        if s['track_vdac']:
            for ch in channels:
                lsb = s[f'lsb{ch}']
                if lsb is None:
                    raise ValueError(f'CH{ch} 尚未填写 VDAC 每码电压，不能自动换算 VDAC')
                target = peaks[ch] * s['ratio'] / 100
                mv = target * 18 * s[f'sr{ch}'] / 1000
                code = math.floor((mv - s[f'offset{ch}']) / lsb + 0.5)
                if not 0 <= code <= 1023:
                    raise ValueError(f'CH{ch} 动态 VDAC 超出 0..1023，请调整比例或阻值设置')
                current = threshold_ua(code, s[f'sr{ch}'], lsb, s[f'offset{ch}'])
                if not 0 < current < peaks[ch]:
                    raise ValueError(f'CH{ch} VDAC 取整后门槛为零或不低于峰值，请调整设置')
                cfg[f'vdac{ch}'] = code
    estimates = {ch: threshold_ua(cfg[f'vdac{ch}'], s[f'sr{ch}'],
                                  s[f'lsb{ch}'], s[f'offset{ch}']) for ch in (1, 2)}
    return cfg, estimates, peaks


class LeadSettings(ttk.LabelFrame):
    def __init__(self, parent, app):
        super().__init__(parent, text='SR 阻值 / 门槛电流 / 动态阈值', padding=6)
        self.app = app
        self.pending = None
        self.vars = {}
        for key, value in DEFAULTS.items():
            self.vars[key] = (tk.BooleanVar(value=value) if type(value) is bool
                              else tk.StringVar(value='' if value is None else str(value)))
        for ch in (1, 2):
            row = ttk.Frame(self); row.pack(fill='x', pady=2)
            ttk.Label(row, text=f'CH{ch} SR / Ω').pack(side='left')
            ttk.Combobox(row, values=('1', '33'), textvariable=self.vars[f'sr{ch}'], width=8).pack(side='left', padx=5)
            for key, label in ((f'lsb{ch}', 'VDAC mV/码（待标定）'), (f'offset{ch}', '零码电压 mV')):
                ttk.Label(row, text=label).pack(side='left', padx=(10, 3))
                ttk.Entry(row, textvariable=self.vars[key], width=9).pack(side='left')
        row = ttk.Frame(self); row.pack(fill='x', pady=3)
        ttk.Checkbutton(row, text='动态高阈值（随波形峰值）', variable=self.vars['dynamic']).pack(side='left')
        ttk.Label(row, text='共享阈值来源').pack(side='left', padx=6)
        ttk.Combobox(row, values=('max', 'min', 'ch1', 'ch2'), state='readonly',
                     textvariable=self.vars['shared'], width=6).pack(side='left')
        ttk.Label(row, text='max=较大峰值；min=较小峰值').pack(side='left', padx=5)
        row = ttk.Frame(self); row.pack(fill='x', pady=3)
        ttk.Checkbutton(row, text='同时动态调整 VDAC', variable=self.vars['track_vdac']).pack(side='left')
        ttk.Label(row, text='模拟门槛 / 峰值 %').pack(side='left', padx=6)
        ttk.Entry(row, textvariable=self.vars['ratio'], width=7).pack(side='left')
        ttk.Button(row, text='刷新阈值预览', command=self.refresh).pack(side='left', padx=10)
        self.result = tk.StringVar()
        ttk.Label(self, textvariable=self.result, foreground='#155e75', wraplength=1050).pack(anchor='w')
        ttk.Label(self, text='SR 只记录实装阻值，不会切换硬件电阻。模拟电流按 (零码电压 + VDAC码×mV/码) / (18×SR) 估算。\n'
                  '动态高阈值按 32×峰值(mA) 向下取整，推荐 min；数字阈值÷32 只是参考电流，不是模拟脱落门槛。\n'
                  '动态模式只覆盖高阈值，低阈值手填；勾选同时调整 VDAC 才覆盖 VDAC。改波形仅预览，配置检测/启动时写入，运行中不逐点改。\n'
                  '比例默认20%为未验证初值。33Ω适用于手册1–40mA范围，1Ω用于40–100mA；微安检测需实测。',
                  wraplength=1050).pack(anchor='w', pady=3)
        self.applied = tk.StringVar(value='芯片检测配置：尚未由本窗口确认写入')
        ttk.Label(self, textvariable=self.applied).pack(anchor='w')
        self.traces = []
        for var in list(self.vars.values()) + list(app.lead_form.variables.values()) + [v for w in app.waves for v in w.form.variables.values()]:
            self.traces.append((var, var.trace_add('write', self.schedule)))
        for wave in app.waves:
            wave.samples.bind('<<Modified>>', self.schedule, add='+')
        self.bind('<Destroy>', self.cleanup, add='+')
        self.refresh()

    def cleanup(self, event):
        if event.widget is not self:
            return
        if self.pending is not None:
            self.after_cancel(self.pending)
        for var, token in self.traces:
            var.trace_remove('write', token)

    def get(self):
        return settings_checked({k: v.get() for k, v in self.vars.items()})

    def set(self, data):
        for key, value in settings_checked(data).items():
            self.vars[key].set('' if value is None else value)

    def schedule(self, *args):
        if self.pending is None:
            self.pending = self.after_idle(self.refresh)

    def preview_config(self):
        lead = self.app.lead_form.get()
        settings = self.get()
        waves = {}
        for ch in (1, 2):
            if lead['mask'] & (1 << (ch-1)):
                try:
                    waves[ch] = self.app.waves[ch-1].get()
                except ValueError:
                    if settings['dynamic']:
                        raise
        calibrated = {ch: peak for ch, peak in getattr(self.app, 'calibrated_peaks', {}).items()
                      if self.app.uploaded.get(ch) == waves.get(ch)}
        return calculate(lead, settings, waves, calibrated_peaks=calibrated)

    def refresh(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None
        try:
            cfg, currents, peaks = self.preview_config()
            lines = ['界面预览（未发送） ' + self.threshold_text(cfg)]
            if cfg['mode'] != 1:
                lines.append('低检测为实验功能，低阈值的物理意义和判定方向待验证。')
            if peaks and cfg['mode'] != 2 and cfg['threshold'] > min(peaks.values()) * 32 / 1000:
                lines.append('高阈值超过较小峰值 × 32 的建议上限，请检查共享来源。')
            for ch in (1, 2):
                current = currents[ch]
                estimate = '未标定，无法换算电流' if current is None else f'估算模拟门槛 {current:.6g} µA（非实测）'
                peak = f'；波形峰值 {peaks[ch]:.6g} µA' if ch in peaks else '；未参与检测'
                if ch in peaks:
                    ma = peaks[ch] / 1000
                    sr = self.get()[f'sr{ch}']
                    if 1 <= ma < 40 and sr != 33:
                        peak += '，AN006 推荐 SR 33 Ω，请核实实装阻值'
                    elif 40 < ma <= 100 and sr != 1:
                        peak += '，AN006 推荐 SR 1 Ω，请核实实装阻值'
                lines.append(f"CH{ch} VDAC={cfg[f'vdac{ch}']}：{estimate}{peak}")
            if len(set(peaks.values())) > 1:
                lines.append('两路峰值不同，但数字阈值只有一组；请选择来源并分别验证两路检测。')
            self.result.set('\n'.join(lines))
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            self.result.set('阈值预览：' + str(exc))

    @staticmethod
    def threshold_text(cfg):
        high = f"高检测数字阈值 {cfg['threshold']}（参考 {cfg['threshold']/32:g} mA）"
        low = f"低阈值 {cfg.get('low', '未回读')}"
        return (high + '，' + low, high, low)[cfg['mode']]

    def request(self, cfg):
        args = values(LEAD_FIELDS, cfg)
        if not getattr(self.app, 'lead_low_supported', False):
            if cfg['mask'] and cfg['mode'] != 1:
                raise ValueError('独立低阈值需要固件 1.9，请升级或选高检测模式')
            args = args[:9]
        return Request('LEAD', tuple(args))

    def configure(self):
        self.app.require_managed_idle()
        cfg, _, _ = self.preview_config()
        self.app.submit('脱落检测', [self.request(cfg)])

    def before_start(self, channel):
        if not self.vars['dynamic'].get():
            return []
        mask = 1 if channel == 1 else 2 if channel == 2 else 3
        cfg, _, _ = calculate(self.app.lead_form.get(), self.get(), self.app.uploaded, mask, getattr(self.app, 'calibrated_peaks', {}))
        return [self.request(cfg)]

    def confirmed(self, args):
        cfg = dict(zip((f[0] for f in LEAD_FIELDS), args))
        self.applied.set(f"已写入：通道掩码 {cfg['mask']}，{self.threshold_text(cfg)}，VDAC1/2={cfg['vdac1']}/{cfg['vdac2']}")
