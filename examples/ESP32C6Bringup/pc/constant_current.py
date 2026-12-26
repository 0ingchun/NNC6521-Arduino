"""Dedicated calibrated DC configuration; continuous start is a separate explicit action."""
from decimal import Decimal, InvalidOperation
import tkinter as tk
from tkinter import ttk
from protocol import Request, defaults, WAVE_FIELDS, LEAD_FIELDS, upload_requests, values
from current_pipeline import FACTORY,COMPAT,requests_for_current,response_description


def dc_plan(channel, direction, current_ma):
    if channel not in (1, 2) or direction not in ('正向', '反向'):
        raise ValueError('请选择CH1/CH2和正向/反向')
    try:
        ma = Decimal(str(current_ma))
    except InvalidOperation:
        raise ValueError('电流必须是数字') from None
    if not ma.is_finite() or not 1 <= ma <= 100:
        raise ValueError('出厂校准恒流范围1–100mA；关闭电流请点击停止')
    ua = ma * 1000
    if ua != ua.to_integral_value():
        raise ValueError('电流最多填写三位小数（mA）')
    cfg = defaults(WAVE_FIELDS)
    cfg.update(positiveEnabled=int(direction == '正向'), negativeEnabled=int(direction == '反向'),
               positiveTicks=20000, negativeTicks=20000, restTicks=0, silentTicks=0)
    return cfg, [255], int(ua)


class ConstantCurrent(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=14)
        self.app=app; self.pending=None; self.configured=None
        self.channel=tk.StringVar(value='CH1'); self.direction=tk.StringVar(value='正向')
        self.current=tk.StringVar(value='1')
        self.current_mode=tk.StringVar(value=FACTORY);self.allow_clipping=tk.BooleanVar(value=False)
        row=ttk.Frame(self);row.pack(anchor='w',pady=10)
        for label,var,choices in [('通道',self.channel,('CH1','CH2')),('极性',self.direction,('正向','反向'))]:
            ttk.Label(row,text=label).pack(side='left',padx=5)
            ttk.Combobox(row,textvariable=var,values=choices,state='readonly',width=9).pack(side='left',padx=5)
        ttk.Label(row,text='目标恒流 mA（1–100）').pack(side='left',padx=8)
        ttk.Entry(row,textvariable=self.current,width=12).pack(side='left')
        ttk.Combobox(row,textvariable=self.current_mode,values=(FACTORY,COMPAT),state='readonly',width=25).pack(side='left',padx=5)
        ttk.Checkbutton(self,text='允许截顶并报告模型实际值',variable=self.allow_clipping).pack(anchor='w')
        ttk.Label(self,text='使用本芯片OTP系数换算；先配置，再启动。持续运行到手动停止，没有30秒自动结束。\n'
                  '通信失联约1.5秒停机，故障停止不自动重启。只用于电阻假负载测试。\n'
                  '启动恒流时关闭两路电极脱落检测（直流不适用）；低压等现有故障停止仍保留。',
                  justify='left').pack(anchor='w',pady=8)
        ttk.Label(self,text='正/反向是芯片的正/负半周定义。CH1负载跨S0–S1，CH2跨S2–S3；表笔极性决定电压读数符号。\n'
                  '目标电流不是实测值，可能因供电余量、负载、修调和原始码上限而达不到。\n'
                  '测试前确认HV和负载；厂商要求HV与负载电压之差不超过10V。本页不测量这些电压。\n'
                  '改电流、换方向或换通道：先停止，再重新配置和启动。',justify='left').pack(anchor='w',pady=8)
        buttons=ttk.Frame(self);buttons.pack(anchor='w',pady=12)
        for text,fn in [('配置恒流（不启动）',self.configure_dc),('开始持续恒流',self.start),
                        ('停止恒流（保留配置）',self.stop)]:
            ttk.Button(buttons,text=text,command=lambda f=fn:app.guard(f)).pack(side='left',padx=5)
        self.status=tk.StringVar(value='尚未配置；持续模式需要固件1.5')
        ttk.Label(self,textvariable=self.status,wraplength=950,foreground='#155e75').pack(anchor='w',pady=10)

    def selection(self):
        channel={'CH1':1,'CH2':2}.get(self.channel.get())
        cfg,data,ua=dc_plan(channel,self.direction.get(),self.current.get())
        return (channel,self.direction.get(),ua,self.current_mode.get(),self.allow_clipping.get()),cfg,data

    def invalidate(self):
        self.pending=None;self.configured=None
        self.status.set('尚未配置；初始化后配置恒流，不会自动输出')

    def configure_dc(self):
        prefix=self.app.configuration_prefix()
        selection,cfg,data=self.selection();ch,direction,ua,mode,clip=selection
        if (mode==COMPAT or clip) and not getattr(self.app,'current_pipeline_supported',False):raise ValueError('兼容回退/截顶需要固件1.7')
        jobs=requests_for_current(ch,cfg,data,mode,ua,clip)
        if self.app.submit('配置恒流',prefix+jobs):
            self.app.pending_auto_begin=any(r.command=='BEGIN' for r in prefix)
            self.app.pending_wave_intents.pop(ch,None)
            self.app.pending_uploads[ch]=(dict(cfg),list(data))
            self.pending=selection;self.configured=None
            self.status.set('正在配置；输出关闭')

    def confirmed(self,request,response):
        if request.command=='CALAPPLY' and self.pending and request.args[0]==self.pending[0]:
            self.configured=self.pending;self.pending=None
            ch,direction,ua,*_=self.configured
            self.status.set(f'已配置CH{ch} {direction}：'+response_description(response))
        elif request.command=='DCSTART':
            self.status.set(f'CH{request.args[0]}正在持续恒流；点击停止结束')
        elif request.command=='STOP' and self.configured:
            self.status.set('已停止，配置保留；可再次手动启动')

    def start(self):
        if not self.app.dc_supported:
            raise ValueError('当前固件不支持持续恒流，请烧录C6固件1.5；普通波形功能仍可用')
        selection,_,_=self.selection()
        if self.configured != selection:
            raise ValueError('恒流参数尚未配置或已修改，请先配置恒流')
        permission=getattr(self.app,'load_ok',None)
        if permission is None or not permission.get():
            raise ValueError('请先在连接页确认已接好假负载、允许手动输出')
        ch=selection[0];self.app.check_start_configuration(ch)
        lead=self.app.lead_form.get();lead['mask']=0
        jobs=[self.app.lead_settings.request(lead),Request('CLEAR',(1,)),
              Request('ARM',(1,)),Request('DCSTART',(ch,))]
        if self.app.submit('持续恒流',jobs):
            self.app.lead_form.set(lead)

    def stop(self):
        self.app.submit('停止恒流',[Request('STOP',(0,))])

    def response(self,r):
        if r.get('event')=='stopped':
            self.status.set('输出已停止：'+str(r.get('reason',''))+'；不会自动重启')
