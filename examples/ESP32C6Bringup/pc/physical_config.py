"""Inverse nominal-unit conversion. Works offline and never sends commands."""
import math
import tkinter as tk
from tkinter import ttk, messagebox

from protocol import validate_wave
from wave_timing import calculate_timing, describe_timing, format_time
from current_pipeline import RAW,target_ua
from clock_planner import choose_clock,peer_snapshot,apply_clock_draft,ClockAssistant,TimingConstraintError


def number(value, label, positive=False):
    try: result = float(value)
    except (ValueError, TypeError): raise ValueError(f'{label}必须是数字') from None
    if not math.isfinite(result) or result < 0 or (positive and result == 0):
        raise ValueError(f'{label}须为有限的{"正" if positive else "非负"}数')
    return result


def to_ticks(us, quantum_us, low, high, label):
    us = number(us, label)
    if not low * quantum_us <= us <= high * quantum_us:
        raise TimingConstraintError(f'{label}可配置范围：{format_time(low * quantum_us)}–{format_time(high * quantum_us)}')
    ticks = math.floor(us / quantum_us + .5)
    return ticks, ticks * quantum_us


def convert_physical(config, samples, source_hz, divider, request):
    """Return a validated new draft and a quantization report; inputs untouched.

    *_us values are microseconds. amplitude_ua=None preserves ALL amplitude fields.
    Otherwise it contains a common peak (normal) or positive/negative peaks (64+64).
    Peak scaling explicitly normalizes raw shape and resets shifts/offsets to zero.
    """
    base = calculate_timing(config, len(samples), source_hz, divider)
    if any(type(v) is not int or not 0 <= v <= 255 for v in samples):
        raise ValueError('样点必须为0–255整数')
    c, data, report = dict(config), list(samples), []
    tick, count = base['tick_us'], base['points']
    mode = request['time_mode']
    if mode not in ('phase', 'point'): raise ValueError('无效时间输入方式')
    for phase, label in (('positive', '正半周'), ('negative', '负半周')):
        if not c[phase + 'Enabled']: continue
        quantum = tick * (count if mode == 'phase' else 1)
        desired = request[phase + '_us']
        value, actual = to_ticks(desired, quantum, 1, 65535, label)
        c[phase + 'Ticks'] = value
        report.append(f'{label}{"总时长" if mode == "phase" else "点间隔"}：目标 {format_time(float(desired))} → {format_time(actual)}；误差 {actual-float(desired):+.6g} µs；点间隔 {value} ticks')
    for key, req, high, label in (
        ('restTicks','rest_us',65535,'死区'), ('phaseDelayTicks','phase_us',65535,'相位延时'),
    ):
        c[key], actual = to_ticks(request[req], tick, 0, high, label)
        report.append(f'{label}：{format_time(float(request[req]))} → {format_time(actual)}；误差 {actual-float(request[req]):+.6g} µs；{c[key]} ticks')
    repetition = request['repetition_mode']
    if repetition == 'silent':
        desired = number(request['repetition'], '静默时间')
    elif repetition in ('period', 'frequency'):
        if base['reference_only']:
            raise ValueError('单半周、AM或放电模式的周期定义未完全确认，请直接设置静默时间')
        target = number(request['repetition'], '周期 / 频率', positive=True)
        period = 1000000 / target if repetition == 'frequency' else target
        active = count * (c['positiveTicks'] + c['negativeTicks']) * tick + c['restTicks'] * tick
        desired = period - active
        if desired < 0:
            raise TimingConstraintError(f'目标周期短于取整后的正负半周及死区合计 {format_time(active)}，无法得到非负静默时间')
    else: raise ValueError('无效周期输入方式')
    c['silentTicks'], actual = to_ticks(desired, tick, 0, 0xFFFFFF, '静默时间')
    report.append(f'静默时间：目标 {format_time(desired)} → {format_time(actual)}；误差 {actual-desired:+.6g} µs；{c["silentTicks"]} ticks')
    if c['alternating']:
        for key, req, low, label in (
            ('alternatingPeriodTicks','alternating_us',1,'交变周期设置'),
            ('alternatingSilentTicks','alternating_silent_us',0,'交变间隔'),
        ):
            c[key], actual = to_ticks(request[req], tick, low, 65535, label)
            report.append(f'{label}：目标 {format_time(float(request[req]))} → {format_time(actual)}；误差 {actual-float(request[req]):+.6g} µs；{c[key]} ticks')
    peaks = request.get('amplitude_ua')
    if peaks is not None:
        if len(peaks) != (2 if c['asymmetric'] else 1): raise ValueError('峰值数量与波形模式不匹配')
        targets = [number(v, '目标峰值电流') for v in peaks]
        enabled = [bool(c['positiveEnabled']), bool(c['negativeEnabled'])] if c['asymmetric'] else [True]
        for target, used in zip(targets, enabled):
            if used and target > c['maxCurrentMicroamps']:
                raise ValueError(f'目标峰值超过当前标称电流上限 {c["maxCurrentMicroamps"]} µA')
        peak = max(t for t, used in zip(targets, enabled) if used)
        normalized=request.get('normalized_current',False)
        gain = 1 if normalized else next((g for g in (1,2,4,8,16) if peak <= 255 * 25.5 * g), None)
        if gain is None: raise ValueError('目标峰值超出芯片码值与倍率范围')
        step = peak/255 if normalized and peak else 25.5 * gain
        for index, (target, used) in enumerate(zip(targets, enabled)):
            if not used: continue
            start, end = (index * 64, (index + 1) * 64) if c['asymmetric'] else (0, len(data))
            shape = samples[start:end]; maximum = max(shape)
            if maximum == 0 and target > 0:
                raise ValueError('全零数组无法按比例放大，请先生成或绘制形状')
            # Quantize each point directly, preserving shape as closely as 8-bit permits.
            cap = 255 if normalized else min(255, math.floor(c['maxCurrentMicroamps'] / step))
            data[start:end] = [min(cap, math.floor(v / maximum * target / step + .5)) if maximum else 0 for v in shape]
            actual = max(data[start:end]) * step
            label = ('正半周' if index == 0 else '负半周') if c['asymmetric'] else '共用'
            report.append(f'{label}{"形状目标" if normalized else "标称"}峰值：目标 {target:g} µA → {actual:g} µA；误差 {actual-target:+.6g} µA；峰值码 {max(data[start:end])}')
        c.update(gain=gain, positiveShift=0, negativeShift=0, positiveOffset=0, negativeOffset=0)
        report.append('幅值仅归一化形状；目标峰值将在上传时用芯片系数换算，以下不是实际DAC电流。' if normalized else f'幅值缩放：倍率 ×{gain}，每码 {step:g} µA；正负右移与偏移均归零，形状按原始样点比例缩放。')
    validate_wave(c, data, None if request.get('normalized_current') else 25500)
    result = calculate_timing(c, len(data), source_hz, divider)
    if repetition in ('period', 'frequency'):
        actual = result['frequency_hz'] if repetition == 'frequency' else result['period_us']
        unit = 'Hz' if repetition == 'frequency' else 'µs'
        target = float(request['repetition'])
        report.append(f'重复{"频率" if repetition == "frequency" else "周期"}：目标 {target:g} {unit} → {actual:.9g} {unit}；误差 {actual-target:+.6g} {unit}')
    return c, data, '\n'.join(report)


class PhysicalConfig(tk.Toplevel):
    def __init__(self, panel):
        config, samples = panel.form.get(), panel.read_samples()
        source = int(panel.app.begin_form.variables['sourceHz'].get())
        divider = int(panel.app.clock_form.variables['divider'].get())
        timing = calculate_timing(config, len(samples), source, divider)
        super().__init__(panel)
        self.panel, self.config, self.samples = panel, config, samples
        self.source, self.divider = source, divider
        self.peer,self.peer_config,self.peer_samples=peer_snapshot(panel)
        self.candidate = None
        self.title(f'CH{panel.channel} 调整当前数组的物理量');self.geometry('1020x850');self.minsize(900,750)
        self.transient(panel.winfo_toplevel())
        body = ttk.Frame(self, padding=12);body.pack(fill='both',expand=True)
        row=ttk.Frame(body);row.pack(fill='x',pady=(0,6))
        ttk.Label(row,text='调整当前数组的物理量').pack(side='left')
        ttk.Button(row,text='按波形特征重新生成…',command=lambda:self.guard(panel.edit_features)).pack(side='right')
        ttk.Label(body, text=f'按界面时钟 {source:,} Hz ÷ {2**divider} 换算，1 tick = {format_time(timing["tick_us"])}；当前每半周 {timing["points"]} 点。').pack(anchor='w')
        ttk.Label(body, text='保留样点数量、波形模式和源时钟频率；自动分频会同步换算另一路时间。半周时长包含零样点。').pack(anchor='w')
        self.variables = {};self.units = {};self.entries = {}
        form = ttk.Frame(body);form.pack(fill='x',pady=8);form.columnconfigure(1,weight=1)
        self.time_mode = tk.StringVar(value='半周总时长')
        ttk.Label(form,text='时间输入方式').grid(row=0,column=0,sticky='w')
        mode=ttk.Combobox(form,textvariable=self.time_mode,values=('半周总时长','点间隔'),state='readonly',width=20)
        mode.grid(row=0,column=1,sticky='w');self.previous_mode='半周总时长';mode.bind('<<ComboboxSelected>>',self.change_time_mode)
        rows = [('positive','正半周时间',timing['positive_us']),('negative','负半周时间',timing['negative_us']),
                ('rest','死区',timing['rest_us']),('phase','同步相位延时',timing['phase_us']),
                ('repetition','静默 / 周期 / 频率',timing['silent_us']),
                ('alternating','AM 交变周期设置',timing['alternating_us']),('alternating_silent','AM 交变间隔',timing['alternating_silent_us'])]
        for row,(key,label,value) in enumerate(rows,1):
            ttk.Label(form,text=label).grid(row=row,column=0,sticky='w',pady=3)
            var=tk.StringVar(value=f'{value:.12g}');self.variables[key]=var
            entry=ttk.Entry(form,textvariable=var);entry.grid(row=row,column=1,sticky='ew',padx=8);self.entries[key]=entry
            unit=tk.StringVar(value='µs');self.units[key]=unit
            ttk.Combobox(form,textvariable=unit,values=('µs','ms') if key!='repetition' else ('µs','ms','Hz'),state='readonly',width=7).grid(row=row,column=2)
        for phase in ('positive','negative'):
            if not config[phase+'Enabled']:self.entries[phase].configure(state='disabled')
        if not config['alternating']:
            for key in ('alternating','alternating_silent'):self.entries[key].configure(state='disabled')
        self.repetition_mode=tk.StringVar(value='静默时间')
        self.previous_repetition='静默时间'
        rep=ttk.Combobox(form,textvariable=self.repetition_mode,values=('静默时间','周期','频率'),state='readonly',width=14)
        rep.grid(row=5,column=3,padx=8);rep.bind('<<ComboboxSelected>>',lambda e:self.guard(self.change_repetition))
        ttk.Label(body,text='普通双相可用周期或频率反算静默；单半周 / AM / 放电模式仅支持直接填写静默。放电设置保持原样。').pack(anchor='w')
        self.scale=tk.BooleanVar(value=False)
        ttk.Checkbutton(body,text='按目标峰值缩放形状（上传时按出厂系数/所选兼容策略换算；右移/偏移归零）',variable=self.scale,command=self.amplitude_state).pack(anchor='w',pady=(8,3))
        amplitudes=ttk.Frame(body);amplitudes.pack(fill='x')
        self.peak_entries=[]
        for i in range(2 if config['asymmetric'] else 1):
            shape=samples[i*64:(i+1)*64] if config['asymmetric'] else samples
            phase='negative' if i else ('positive' if config['positiveEnabled'] else 'negative')
            model=panel.confirmed_current_model(config,samples)
            unit=model['coefficient_na']/1000 if model else 25.5
            if not model and panel.current_mode.get()!=RAW and max(samples):unit=target_ua(panel.target_current.get())/(max(samples)*config['gain'])
            peak=max(((v >> config[phase+'Shift'])+config[phase+'Offset'])*config['gain']*unit for v in shape)
            key=f'peak{i}';self.variables[key]=tk.StringVar(value=f'{peak:.12g}');self.units[key]=tk.StringVar(value='µA')
            label=('正半周峰值' if i==0 else '负半周峰值') if config['asymmetric'] else '共用峰值（启用半周）'
            ttk.Label(amplitudes,text=label).pack(side='left')
            entry=ttk.Entry(amplitudes,textvariable=self.variables[key],width=14);entry.pack(side='left',padx=6);self.peak_entries.append(entry)
            ttk.Combobox(amplitudes,textvariable=self.units[key],values=('µA','mA'),state='readonly',width=6).pack(side='left',padx=(0,10))
        ttk.Label(body,text='上传时由芯片系数换算；界面仅为目标/模型，不能保证实际电流。不勾选则保留幅值参数。微安原始码测试可在主界面选择标称模式。').pack(anchor='w',pady=5)
        self.clock_assist=ClockAssistant(body,self);self.clock_assist.pack(fill='x',pady=5)
        result_area=ttk.Frame(body);result_area.pack(fill='both',expand=True,pady=6)
        self.output=tk.Text(result_area,height=13,wrap='word',state='disabled')
        scroll=ttk.Scrollbar(result_area,command=self.output.yview);self.output.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');self.output.pack(fill='both',expand=True)
        bar=ttk.Frame(body);bar.pack(fill='x')
        ttk.Button(bar,text='计算 / 查看取整误差',command=lambda:self.guard(self.calculate)).pack(side='left')
        self.apply_button=ttk.Button(bar,text='应用到当前通道（不发送）',command=lambda:self.guard(self.apply),state='disabled');self.apply_button.pack(side='right')
        ttk.Button(bar,text='取消',command=self.destroy).pack(side='right',padx=8)
        for var in [*self.variables.values(),*self.units.values(),self.time_mode,self.repetition_mode,self.scale]:var.trace_add('write',self.invalidate)
        self.amplitude_state()
        self.clock_assist.schedule()

    def guard(self, action):
        try:action()
        except (ValueError,TypeError) as exc:messagebox.showerror('物理量配置',str(exc),parent=self)

    def invalidate(self,*_):
        self.candidate=None;self.apply_button.configure(state='disabled')
        self.show('参数已改变，请点击“计算 / 查看取整误差”。')
        self.clock_assist.schedule()

    def show(self,text):
        self.output.configure(state='normal');self.output.delete('1.0','end');self.output.insert('1.0',text);self.output.configure(state='disabled')

    def amplitude_state(self):
        for i,entry in enumerate(self.peak_entries):
            enabled=not self.config['asymmetric'] or self.config['positiveEnabled' if i==0 else 'negativeEnabled']
            entry.configure(state='normal' if self.scale.get() and enabled else 'disabled')

    def change_time_mode(self,event=None):
        mode=self.time_mode.get();count=64 if self.config['asymmetric'] else len(self.samples)
        if mode != self.previous_mode:
            for phase in ('positive','negative'):
                try:
                    value=float(self.variables[phase].get())
                    self.variables[phase].set(f'{value/count if mode=="点间隔" else value*count:.12g}')
                except ValueError:pass
            self.previous_mode=mode

    def change_repetition(self,event=None):
        mode=self.repetition_mode.get()
        if mode == self.previous_repetition:return
        try:
            t=calculate_timing(self.config,len(self.samples),self.source,self.divider)
            tick,count=t['tick_us'],t['points']
            active=0
            for phase in ('positive','negative'):
                if self.config[phase+'Enabled']:
                    active+=self.physical_value(phase)*(count if self.time_mode.get()=='点间隔' else 1)
            active+=self.physical_value('rest')
            value=self.physical_value('repetition','frequency' if self.previous_repetition=='频率' else 'time')
            if self.previous_repetition=='频率':
                value=number(value,'频率',positive=True);period=1000000/value
            else:period=value+active if self.previous_repetition=='静默时间' else value
            if mode=='静默时间':result=number(period-active,'静默时间')
            elif mode=='周期':result=number(period,'周期',positive=True)
            else:result=1000000/number(period,'周期',positive=True)
        except (ValueError,TypeError):
            self.repetition_mode.set(self.previous_repetition)
            raise
        self.units['repetition'].set('Hz' if mode=='频率' else 'µs')
        self.variables['repetition'].set(f'{result:.12g}')
        self.previous_repetition=mode

    def physical_value(self,key,kind='time'):
        label={'positive':'正半周时间','negative':'负半周时间','rest':'死区','phase':'相位延时',
               'repetition':'静默 / 周期 / 频率','alternating':'AM交变周期','alternating_silent':'AM交变间隔',
               'peak0':'共用 / 正半周峰值','peak1':'负半周峰值'}[key]
        unit=self.units[key].get();value=number(self.variables[key].get(),label)
        factors={'µs':1,'ms':1000} if kind=='time' else {'µA':1,'mA':1000} if kind=='current' else {'Hz':1}
        if unit not in factors:raise ValueError(f'{label}的单位应为 {" / ".join(factors)}')
        return value*factors[unit]

    def check_snapshot(self):
        p=self.panel
        if p.form.get()!=self.config or p.read_samples()!=self.samples or int(p.app.begin_form.variables['sourceHz'].get())!=self.source or int(p.app.clock_form.variables['divider'].get())!=self.divider:
            raise ValueError('主窗口波形或时钟已改变，请关闭此窗口后重新打开，避免覆盖新设置')

    def build_plan(self):
        self.check_snapshot()
        req={'time_mode':'phase' if self.time_mode.get()=='半周总时长' else 'point',
             'repetition_mode':{'静默时间':'silent','周期':'period','频率':'frequency'}[self.repetition_mode.get()]}
        for key in ('positive','negative','rest','phase','alternating','alternating_silent'):
            # Disabled phase/AM fields retain the original value and need no input.
            active = self.config[key+'Enabled'] if key in ('positive','negative') else self.config['alternating'] if key.startswith('alternating') else True
            req[key+'_us']=self.physical_value(key) if active else 0
        req['repetition']=self.physical_value('repetition','frequency' if req['repetition_mode']=='frequency' else 'time')
        if self.scale.get():
            req['amplitude_ua']=[self.physical_value(f'peak{i}','current') if not self.config['asymmetric'] or self.config['positiveEnabled' if i==0 else 'negativeEnabled'] else 0 for i in range(len(self.peak_entries))]
            req['normalized_current']=True
        # Preserve calibrated sample amplitude when editing time only.
        if self.panel.current_mode.get()!=RAW:req['normalized_current']=True
        plan=choose_clock(lambda d:convert_physical(self.config,self.samples,self.source,d,req),self.source,self.divider,self.clock_assist.auto.get(),self.peer_config)
        plan['peak']=max(req['amplitude_ua']) if 'amplitude_ua' in req else None
        return plan

    def calculate(self):
        self.invalidate();plan=self.build_plan();c,data=plan['config'],plan['samples']
        self.candidate_plan=plan;self.candidate_peak=plan['peak']
        timing=calculate_timing(c,len(data),self.source,plan['divider'])
        self.show(plan['report']+'\n\n换算后的时间：\n'+describe_timing(c,timing,self.source,plan['divider'],self.panel.app.duration.get()))
        self.candidate=(c,data);self.apply_button.configure(state='normal')

    def apply(self):
        self.check_snapshot()
        if self.candidate is None:raise ValueError('请先计算并查看取整误差')
        apply_clock_draft(self.panel,self.divider,self.candidate_plan,self.peer,self.peer_config,self.peer_samples)
        if self.candidate_peak is not None:self.panel.physical_current(self.candidate_peak)
        self.panel.set(*self.candidate)
        self.panel.app.log_line(f'CH{self.panel.channel}物理量换算已应用到界面；尚未上传。')
        self.destroy()
