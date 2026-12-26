"""Offline timing plans. Source frequency is a model, never an oscillator trim."""
import math
import tkinter as tk
from tkinter import ttk
from protocol import Request,BEGIN_FIELDS,values,validate_wave
from wave_timing import calculate_timing,format_time

TICKS={'positiveTicks':(1,65535),'negativeTicks':(1,65535),'restTicks':(0,65535),
       'silentTicks':(0,0xffffff),'phaseDelayTicks':(0,65535),
       'alternatingPeriodTicks':(0,65535),'alternatingSilentTicks':(0,65535)}

class TimingConstraintError(ValueError):pass

def retime(config,old_divider,new_divider):
    """Preserve peer physical times at the same source; report rounding explicitly."""
    c=dict(config);changes=[]
    for key,(low,high) in TICKS.items():
        target=config[key]*2**(old_divider-new_divider)
        v=max(low,1 if config[key] else 0,math.floor(target+.5))
        if v>high:raise TimingConstraintError(f'另一路{key}换算需要{v} ticks，超过{high}；请先缩短另一路时间')
        c[key]=v
        if v!=target:changes.append(f'{key}: {target:g} → {v} ticks')
    return c,changes

def choose_clock(convert,source,divider,auto=True,peer=None):
    failures=[]
    for d in ([divider]+[v for v in range(8) if v!=divider] if auto else [divider]):
        try:
            c,data,report=convert(d)
            if d!=divider and any(x and (x['dischargePositive'] or x['dischargeNegative']) for x in (c,peer)):
                raise TimingConstraintError('放电时钟域尚未确认；请先关闭两路放电，再自动调整全局分频')
            other,changes=(retime(peer,divider,d) if peer is not None and d!=divider else (peer,[]))
            if other is not None:validate_wave(other,[0]*128 if other['asymmetric'] else [0],None)
            note=f'时钟方案：源{source:,}Hz，÷{2**divider} → ÷{2**d}（n={d}），1 tick={format_time(1e6*2**d/source)}。'
            if d!=divider:
                note+='\n分频为两通道共用；另一路界面时间同步换算，已上传波形需要重新配置。'
                if changes:note+='\n另一路取整：'+'；'.join(changes)
            note+='\n只修改界面草稿；点击配置波形后写入，不启动输出。源时钟数值不会校准芯片内部振荡器。'
            return dict(config=c,samples=data,report=note+'\n\n'+report,divider=d,peer=other)
        except TimingConstraintError as e:failures.append((d,str(e)))
    first=failures[0][1]
    constraint=next((msg for _,msg in failures if '另一路' in msg or '放电时钟域' in msg),'')
    if constraint and constraint!=first:first+='；'+constraint
    if auto:raise ValueError('÷1–÷128均不能满足这组参数。当前分频原因：'+first+'；请缩短半周/死区、降低重复频率或调整样点数，使周期容得下有效波形。')
    raise ValueError(first+'；可勾选“自动选择可用分频”计算分频值。')

def preparation(begin,clock,initialized,applied_begin,applied_clock):
    b=tuple(values(BEGIN_FIELDS,begin));target=(clock['divider'],clock['output'])
    if not 0<=target[0]<=7 or target[1] not in (0,1):raise ValueError('分频指数0–7，时钟输出0/1')
    reset=not initialized or b!=applied_begin
    jobs=[Request('BEGIN',b),Request('CALINFO')] if reset else []
    # Always confirm CLOCK after automatic initialization, even at divisor 1.
    if reset or target!=applied_clock:jobs.append(Request('CLOCK',target))
    return jobs

def range_text(source,divider,points=1):
    tick=1e6*2**divider/source
    return (f'当前÷{2**divider}：1 tick={format_time(tick)}；点间隔 {format_time(tick)}–{format_time(65535*tick)}；'
            f'{points}点半周 {format_time(points*tick)}–{format_time(points*65535*tick)}；'
            f'死区/相位延时 0–{format_time(65535*tick)}；静默 0–{format_time(0xffffff*tick)}。')

def frequency_limits(config,count,source,divider):
    t=calculate_timing(config,count,source,divider)
    if t['reference_only']:return '单半周/AM/放电只按静默时间配置，不能把分段合计当作已验证重复频率。'
    active=t['positive_us']+t['negative_us']+t['rest_us']
    return f'保持当前正负时长和死区时，重复频率范围 {1e6/(active+0xffffff*t["tick_us"]):.6g}–{1e6/active:.6g} Hz（超出上限需缩短脉宽）。'

def peer_snapshot(panel):
    peer=panel.app.waves[2-panel.channel]
    return peer,peer.form.get(),peer.read_samples()

def apply_clock_draft(panel,old_divider,plan,peer,peer_config,peer_samples):
    if plan['divider']==old_divider:return
    if peer.form.get()!=peer_config or peer.read_samples()!=peer_samples:
        raise ValueError('另一路草稿已改变，请重新计算时钟方案')
    # Only timing fields change; preserve amplitude model and actual sample values.
    peer.form.set(plan['peer'])
    panel.app.clock_form.variables['divider'].set(str(plan['divider']))
    peer.preview()
    panel.app.log_line(f'全局分频草稿改为÷{2**plan["divider"]}；另一路时间已同步换算，输出前需要重新配置。')

class ClockAssistant(ttk.Frame):
    def __init__(self,parent,owner):
        super().__init__(parent);self.owner=owner;self.pending=None
        self.auto=tk.BooleanVar(value=True);self.hint=tk.StringVar()
        ttk.Checkbutton(self,text='自动选择可用分频（优先保持当前分频，范围不够时自动计算）',variable=self.auto,command=owner.invalidate).pack(anchor='w')
        self.label=ttk.Label(self,textvariable=self.hint,wraplength=980,foreground='#155e75');self.label.pack(anchor='w')
        self.bind('<Destroy>',self.close)
    def close(self,event):
        if event.widget is self and self.pending is not None:self.after_cancel(self.pending);self.pending=None
    def schedule(self):
        if self.pending is not None:self.after_cancel(self.pending)
        self.pending=self.after(180,self.refresh)
    def refresh(self):
        self.pending=None
        try:
            p=self.owner.build_plan();c=p['config'];n=64 if c['asymmetric'] else len(p['samples'])
            text=p['report'].split('\n')[0]+'\n'+range_text(self.owner.source,p['divider'],n)
            if getattr(self.owner,'active_kind',None)=='正弦':
                clk=self.owner.source/2**p['divider'];text+=f'\n{n}点连续正弦频率范围 {clk/(2*n*65535):.6g}–{clk/(2*n):.6g} Hz。'
            elif c['alternating']:
                clk=self.owner.source/2**p['divider'];text+=f'\n包络频率范围 {clk/(n*65535):.6g}–{clk/n:.6g} Hz；名义载波频率范围 {clk/65535:.6g}–{clk:.6g} Hz。'
            else:text+='\n'+frequency_limits(c,len(p['samples']),self.owner.source,p['divider'])
            self.label.configure(foreground='#155e75')
        except (ValueError,TypeError,KeyError,OverflowError) as exc:
            text='当前输入不能应用：'+str(exc)+'\n'+range_text(self.owner.source,self.owner.divider)
            self.label.configure(foreground='#a12727')
        self.hint.set(text)
