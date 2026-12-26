"""Generate standard waveforms from nominal physical features, without I/O."""
import math
import tkinter as tk
from tkinter import ttk, messagebox

from physical_config import number, to_ticks, convert_physical
from wave_timing import calculate_timing, describe_timing, format_time
from clock_planner import choose_clock,peer_snapshot,apply_clock_draft,ClockAssistant,TimingConstraintError

NAMES = ('双相脉冲', '正弦', '三角', '非对称', 'AM 包络')
# Each field is a physical target; storage layout is chosen explicitly per template.
COMMON = [('peak','峰值电流',1,'mA'), ('phase','同步相位延时',0,'µs')]
FIELDS = {
    '双相脉冲': [('positive','正脉冲宽度',200,'µs'),('negative','负脉冲宽度',200,'µs'),
                 ('rest','相间死区',10,'µs'),('frequency','脉冲重复频率',100,'Hz')] + COMMON,
    '正弦': [('frequency','完整正弦频率',100,'Hz'),('count','每半周样点数',128,'点')] + COMMON,
    '三角': [('rise','每半周上升时间（0→峰值）',500,'µs'),('fall','每半周下降时间（峰值→0）',500,'µs'),
             ('frequency','完整双相重复频率',100,'Hz'),('rest','相间死区',0,'µs'),('count','每半周样点数',128,'点')] + COMMON,
    '非对称': [('positive','正半周时长',200,'µs'),('negative','负半周时长',400,'µs'),
               ('positive_peak','正半周峰值',1,'mA'),('negative_peak','负半周峰值',.5,'mA'),
               ('rest','相间死区',10,'µs'),('frequency','双相重复频率',100,'Hz'),('phase','同步相位延时',0,'µs')],
    'AM 包络': [('envelope','有效包络频率（不含静默）',100,'Hz'),('carrier','载波频率设置（手册名义）',10000,'Hz'),
                ('depth','调制度 (Imax−Imin)/(Imax+Imin)',100,'%'),('silent','包络间静默',0,'µs'),
                ('carrier_gap','交变间隔',0,'µs'),('count','包络样点数',128,'点')] + COMMON,
}
NOTES = {
    '双相脉冲':'正、负半周均为恒流矩形脉冲，没有前置零样点；两相共用峰值，宽度可分别设置。',
    '正弦':'连续完整正弦，正负半周等长，死区和静默均为0；频率按完整正负周期定义。',
    '三角':'每半周是0→峰值→0的三角形，负半周镜像；联合量化上升/下降时间，重复频率反算静默。',
    '非对称':'固定正64点 + 负64点；可分别选择形状、时长及峰值。矩形的半周时长就是脉宽。',
    'AM 包络':'生成一个余弦包络周期；Imin = Imax × (1−m)/(1+m)。包络频率不包含静默；载波Hz仅按手册周期寄存器换算，实际频率待实测。',
}


def sample_shape(name, count):
    if name == '矩形':return [255]*count
    if name == '半正弦':return [round(255*math.sin(math.pi*i/count)) for i in range(count)]
    if name == '三角':return [round(255*(1-abs(2*i/count-1))) for i in range(count)]
    raise ValueError('不支持的半周形状')


def generate_features(base, source_hz, divider, name, params):
    """params uses microseconds, Hz, microamps, percent, and integer counts."""
    if name not in NAMES:raise ValueError('不支持的波形类型')
    c=dict(base)
    c.update(asymmetric=0,positiveEnabled=1,negativeEnabled=1,sourceBEnabled=1,
             alternating=0,alternatingPeriodTicks=0,alternatingSilentTicks=0,
             dischargePositive=0,dischargeNegative=0,dischargeTicks=0,
             positiveShift=0,negativeShift=0,positiveOffset=0,negativeOffset=0,
             gain=1,positiveTicks=1,negativeTicks=1,restTicks=0,silentTicks=0,phaseDelayTicks=0)
    clock=calculate_timing(c,1,source_hz,divider);tick=clock['tick_us']
    def val(key,positive=False):return number(params[key],key,positive)
    def count():
        value=val('count',True)
        if value != int(value) or not 4<=value<=128:raise ValueError('样点数须为4–128的整数')
        return int(value)
    req=dict(time_mode='phase',positive_us=1,negative_us=1,rest_us=0,phase_us=val('phase'),
             repetition_mode='silent',repetition=0)
    extra=[]
    if name in ('双相脉冲','非对称'):
        if name=='双相脉冲':data=[255];peaks=[val('peak')]
        else:
            c['asymmetric']=1
            data=sample_shape(params.get('positive_shape','矩形'),64)+sample_shape(params.get('negative_shape','矩形'),64)
            peaks=[val('positive_peak'),val('negative_peak')]
        req.update(positive_us=val('positive',True),negative_us=val('negative',True),rest_us=val('rest'),
                   repetition_mode='frequency',repetition=val('frequency',True),amplitude_ua=peaks)
    elif name=='正弦':
        n=count();data=sample_shape('半正弦',n);frequency=val('frequency',True)
        req.update(positive_us=500000/frequency,negative_us=500000/frequency,amplitude_ua=[val('peak')])
    elif name=='三角':
        n=count();rise,fall=val('rise',True),val('fall',True)
        if not n*tick<=rise+fall<=n*65535*tick:raise TimingConstraintError('三角半周时长超出当前时钟与点数范围')
        # One uniform point clock serves both ramps. Search all possible peak positions.
        candidates=[]
        for k in range(1,n):
            ideal=(k*rise+(n-k)*fall)/((k*k+(n-k)**2)*tick)
            for step in {math.floor(ideal),math.ceil(ideal)}:
                if not 1<=step<=65535:continue
                actual_rise,actual_fall=k*step*tick,(n-k)*step*tick
                candidates.append(((actual_rise-rise)**2+(actual_fall-fall)**2,k,step))
        if not candidates:raise TimingConstraintError('当前点数与时钟不能表示这些三角斜坡时间')
        _,k,step=min(candidates)
        data=[round(255*(i/k if i<=k else (n-i)/(n-k))) for i in range(n)]
        req.update(positive_us=n*step*tick,negative_us=n*step*tick,rest_us=val('rest'),
                   repetition_mode='frequency',repetition=val('frequency',True),amplitude_ua=[val('peak')])
        extra += [f'上升：目标 {format_time(rise)} → {format_time(k*step*tick)}；误差 {k*step*tick-rise:+.6g} µs',
                  f'下降：目标 {format_time(fall)} → {format_time((n-k)*step*tick)}；误差 {(n-k)*step*tick-fall:+.6g} µs',
                  f'每半周 {n} 点，峰值在索引 {k}，点间隔 {step} ticks。下降终点为下一段的零值边界。']
    else:
        n=count();depth=val('depth')
        if depth>100:raise ValueError('调制度须在0–100%之间')
        minimum=(1-depth/100)/(1+depth/100)
        raw=[.5*(1-math.cos(2*math.pi*i/n)) for i in range(n)]
        data=[round(255*(minimum+(1-minimum)*v/max(raw))) for v in raw]
        c.update(negativeEnabled=0,alternating=1,alternatingPeriodTicks=1)
        req.update(positive_us=1000000/val('envelope',True),negative_us=1,amplitude_ua=[val('peak')],
                   repetition=val('silent'),alternating_us=1000000/val('carrier',True),alternating_silent_us=val('carrier_gap'))
    req['normalized_current']=params.get('normalized_current',False)
    c,data,report=convert_physical(c,data,source_hz,divider,req)
    timing=calculate_timing(c,len(data),source_hz,divider)
    if name=='正弦':
        target=val('frequency',True);actual=timing['frequency_hz']
        extra.append(f'完整正弦频率：目标 {target:g} Hz → {actual:.9g} Hz；误差 {actual-target:+.6g} Hz')
    if name=='AM 包络':
        for key,label,us in [('envelope','有效包络频率',timing['positive_us']),('carrier','载波频率设置（手册名义）',timing['alternating_us'])]:
            actual=1000000/us;target=val(key,True)
            extra.append(f'{label}：目标 {target:g} Hz → {actual:.9g} Hz；误差 {actual-target:+.6g} Hz')
        low,high=min(data),max(data)
        if high:
            actual=100*(high-low)/(high+low)
            scale=val('peak')/high if params.get('normalized_current') else 25.5*c['gain']
            extra.append(f'量化后包络目标谷值 {low*scale:g} µA，峰值 {high*scale:g} µA；调制度 {actual:.6g}%（目标 {depth:g}%，误差 {actual-depth:+.6g} 个百分点）')
        else:extra.append('峰值为零，调制度无定义。')
    return c,data,'\n'.join([NOTES[name],*extra,report])


class WaveFeatures(tk.Toplevel):
    def __init__(self,panel):
        base,samples=panel.form.get(),panel.read_samples()
        source=int(panel.app.begin_form.variables['sourceHz'].get());divider=int(panel.app.clock_form.variables['divider'].get())
        super().__init__(panel)
        self.panel,self.base,self.original_samples=panel,base,samples
        self.source,self.divider=source,divider;self.candidate=None;self.candidate_name=None
        self.peer,self.peer_config,self.peer_samples=peer_snapshot(panel)
        self.title(f'CH{panel.channel} 波形特征参数');self.geometry('1080x850');self.minsize(960,760)
        self.transient(panel.winfo_toplevel())
        outer=ttk.Frame(self,padding=12);outer.pack(fill='both',expand=True)
        row=ttk.Frame(outer);row.pack(fill='x')
        ttk.Label(row,text='按物理量生成波形').pack(side='left')
        self.kind=tk.StringVar(value=panel.preset.get() if panel.preset.get() in NAMES else NAMES[0])
        box=ttk.Combobox(row,textvariable=self.kind,values=NAMES,state='readonly',width=16);box.pack(side='left',padx=8)
        box.bind('<<ComboboxSelected>>',self.build_fields)
        ttk.Button(row,text='仅调整当前数组的物理量…',command=self.open_current).pack(side='right')
        ttk.Label(outer,text='生成后替换当前通道形状与时序；右移/偏移归零、放电关闭。保留源频率、电流上限、单次时长；分频可自动计算。',wraplength=1030).pack(anchor='w',pady=(8,3))
        ttk.Label(outer,text=f'源时钟 {source:,} Hz ÷ {2**divider}；峰值为目标电流，上传时按芯片系数换算。应用不发送命令。',foreground='#155e75').pack(anchor='w')
        self.note=tk.StringVar();ttk.Label(outer,textvariable=self.note,wraplength=1030).pack(anchor='w',pady=6)
        self.form=ttk.Frame(outer);self.form.pack(fill='x');self.form.columnconfigure(1,weight=1)
        self.variables={};self.units={};self.cache={};self.active_kind=None
        self.clock_assist=ClockAssistant(outer,self);self.clock_assist.pack(fill='x',pady=5)
        area=ttk.Frame(outer);area.pack(fill='both',expand=True,pady=10)
        self.output=tk.Text(area,wrap='word',height=15,state='disabled');scroll=ttk.Scrollbar(area,command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');self.output.pack(fill='both',expand=True)
        row=ttk.Frame(outer);row.pack(fill='x')
        ttk.Button(row,text='生成预览 / 查看取整误差',command=lambda:self.guard(self.calculate)).pack(side='left')
        self.apply_button=ttk.Button(row,text='应用到当前通道（不发送）',command=lambda:self.guard(self.apply),state='disabled');self.apply_button.pack(side='right')
        ttk.Button(row,text='取消',command=self.destroy).pack(side='right',padx=8)
        self.kind.trace_add('write',self.invalidate)
        self.build_fields()

    def guard(self,action):
        try:action()
        except (ValueError,TypeError,KeyError) as exc:messagebox.showerror('波形特征参数',str(exc),parent=self)

    def show(self,text):
        self.output.configure(state='normal');self.output.delete('1.0','end');self.output.insert('1.0',text);self.output.configure(state='disabled')

    def invalidate(self,*_):
        self.candidate=None;self.candidate_name=None;self.apply_button.configure(state='disabled')
        self.show('请生成预览并查看实际可配置值与误差；尚未修改主窗口。')
        self.clock_assist.schedule()

    def build_fields(self,event=None):
        if self.active_kind is not None:
            self.cache[self.active_kind]=({k:v.get() for k,v in self.variables.items()},{k:v.get() for k,v in self.units.items()})
        for widget in self.form.winfo_children():widget.destroy()
        self.variables={};self.units={};self.active_kind=self.kind.get();self.note.set(NOTES[self.active_kind])
        saved,units=self.cache.get(self.active_kind,({},{}))
        for row,(key,label,value,unit) in enumerate(FIELDS[self.active_kind]):
            ttk.Label(self.form,text=label).grid(row=row,column=0,sticky='w',pady=3)
            var=tk.StringVar(value=saved.get(key,str(value)));self.variables[key]=var
            ttk.Entry(self.form,textvariable=var).grid(row=row,column=1,sticky='ew',padx=10)
            u=tk.StringVar(value=units.get(key,unit));self.units[key]=u
            options={'µs':('µs','ms'),'mA':('µA','mA'),'Hz':('Hz','kHz'),'%':('%',),'点':('点',)}[unit]
            ttk.Combobox(self.form,textvariable=u,values=options,state='readonly',width=8).grid(row=row,column=2)
            var.trace_add('write',self.invalidate);u.trace_add('write',self.invalidate)
        if self.active_kind=='非对称':
            for row,(key,label) in enumerate((('positive_shape','正半周形状'),('negative_shape','负半周形状')),len(FIELDS[self.active_kind])):
                ttk.Label(self.form,text=label).grid(row=row,column=0,sticky='w')
                var=tk.StringVar(value=saved.get(key,'矩形'));self.variables[key]=var
                ttk.Combobox(self.form,textvariable=var,values=('矩形','半正弦','三角'),state='readonly').grid(row=row,column=1,sticky='w',padx=10)
                var.trace_add('write',self.invalidate)
        self.invalidate()

    def check_snapshot(self):
        p=self.panel
        if (p.form.get()!=self.base or p.read_samples()!=self.original_samples or
            int(p.app.begin_form.variables['sourceHz'].get())!=self.source or int(p.app.clock_form.variables['divider'].get())!=self.divider):
            raise ValueError('主窗口参数或时钟已改变，请重新打开，避免覆盖新设置')

    def build_plan(self):
        self.check_snapshot()
        if self.kind.get()!=self.active_kind:raise ValueError('请重新选择波形类型以更新参数表')
        params={}
        for key,var in self.variables.items():
            if key.endswith('_shape'):params[key]=var.get();continue
            unit=self.units[key].get()
            factor={'µs':1,'ms':1000,'µA':1,'mA':1000,'Hz':1,'kHz':1000,'%':1,'点':1}[unit]
            label=next(field[1] for field in FIELDS[self.active_kind] if field[0]==key)
            params[key]=number(var.get(),label)*factor
        params['normalized_current']=True
        plan=choose_clock(lambda d:generate_features(self.base,self.source,d,self.active_kind,params),self.source,self.divider,self.clock_assist.auto.get(),self.peer_config)
        plan['peak']=max(params.get('positive_peak',0),params.get('negative_peak',0),params.get('peak',0))
        return plan

    def calculate(self):
        self.invalidate();plan=self.build_plan();c,data=plan['config'],plan['samples']
        self.candidate_plan=plan;self.candidate_peak=plan['peak']
        timing=calculate_timing(c,len(data),self.source,plan['divider'])
        self.show(plan['report']+'\n\n'+describe_timing(c,timing,self.source,plan['divider'],self.panel.app.duration.get())+f'\n\n将写入 {len(data)} 个样点；仅在应用后替换主窗口。')
        self.candidate=(c,data);self.candidate_name=self.active_kind;self.apply_button.configure(state='normal')

    def apply(self):
        self.check_snapshot()
        if self.candidate is None or self.candidate_name!=self.kind.get():raise ValueError('请先生成预览并查看误差')
        apply_clock_draft(self.panel,self.divider,self.candidate_plan,self.peer,self.peer_config,self.peer_samples)
        self.panel.physical_current(self.candidate_peak)
        self.panel.set(*self.candidate);self.panel.preset.set(self.candidate_name)
        self.panel.app.log_line(f'CH{self.panel.channel}已按{self.candidate_name}特征参数生成波形；尚未上传。')
        self.destroy()

    def open_current(self):
        self.guard(self.panel.edit_physical)
