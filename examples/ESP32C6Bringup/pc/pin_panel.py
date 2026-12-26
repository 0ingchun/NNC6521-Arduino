"""Session-local Bringup pin routing and explicit, active-high BOOST control."""
import tkinter as tk
from tkinter import ttk
from protocol import Request

PIN_ORDER=('cs','intb','reset','en','mosi','sclk','miso','boost')
PIN_DEFAULTS=dict(zip(PIN_ORDER,(21,18,15,10,7,6,2,255)))
ALLOWED_PINS=tuple(p for p in range(24) if p not in (12,13,16,17))

def checked_pins(config):
    if not isinstance(config,dict) or set(config)!=set(PIN_ORDER):
        raise ValueError('引脚配置需要 CSN、INTB、RESETN、CHIP_EN、MOSI、SCLK、MISO、BOOST')
    used=set()
    for key in PIN_ORDER:
        pin=config[key]
        if type(pin) is not int:raise ValueError('GPIO 必须是整数，BOOST=255 表示不使用')
        if key=='boost' and pin==255:continue
        if pin not in ALLOWED_PINS:raise ValueError('GPIO 不可用：保留 USB 12/13、串口 16/17 和 Flash 24–30')
        if pin in used:raise ValueError(f'GPIO{pin} 被重复分配')
        used.add(pin)
    return dict(config)

class PinPanel(ttk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent,padding=12);self.app=app
        self.supported=False;self.actual=None;self.dirty=False;self.filling=False
        self.variables={key:tk.StringVar(value='不使用' if pin==255 else str(pin)) for key,pin in PIN_DEFAULTS.items()}
        ttk.Label(self,text='先选择引脚，再点击应用。改变引脚会关闭 BOOST、清除芯片初始化和已上传配置；随后重新初始化。\n'
            '只在本次固件运行期间生效；重启恢复 BoardConfig.h 默认值。可用“导出/导入系统设置”保存选项，导入不发送命令。',justify='left').pack(anchor='w')
        form=ttk.Frame(self);form.pack(anchor='w',pady=10)
        labels=('SPI_CSN','SPI_INTB','SPI_RESETN','SPI_CHIP_EN','MOSI','SCLK','MISO','BOOST_EN（高有效）')
        for i,(key,label) in enumerate(zip(PIN_ORDER,labels)):
            ttk.Label(form,text=label).grid(row=i//2,column=(i%2)*2,sticky='w',padx=8,pady=5)
            choices=tuple(map(str,ALLOWED_PINS))+(('不使用',) if key=='boost' else ())
            ttk.Combobox(form,textvariable=self.variables[key],values=choices,state='readonly',width=12).grid(row=i//2,column=(i%2)*2+1,padx=8)
            self.variables[key].trace_add('write',self.edited)
        row=ttk.Frame(self);row.pack(anchor='w',pady=6)
        self.read_button=ttk.Button(row,text='读取当前引脚',command=lambda:app.guard(self.read))
        self.apply_button=ttk.Button(row,text='应用引脚配置',command=lambda:app.guard(self.apply))
        for b in (self.read_button,self.apply_button):b.pack(side='left',padx=5)
        ttk.Button(row,text='填入默认值（不发送）',command=lambda:self.set(PIN_DEFAULTS)).pack(side='left',padx=5)
        boost=ttk.LabelFrame(self,text='手动 BOOST',padding=10);boost.pack(fill='x',pady=10)
        self.on_button=ttk.Button(boost,text='开启 BOOST',command=lambda:app.guard(lambda:self.switch(True)))
        self.off_button=ttk.Button(boost,text='关闭 BOOST',command=lambda:app.guard(lambda:self.switch(False)))
        self.on_button.pack(side='left',padx=5);self.off_button.pack(side='left',padx=5)
        self.state=tk.StringVar();ttk.Label(self,textvariable=self.state,wraplength=1000).pack(anchor='w',pady=5)
        ttk.Label(self,text='关闭 BOOST 时先停止刺激输出，保留芯片初始化；开启 BOOST 不启动刺激。\n'
            'BOOST 不自动恢复：固件启动、更换引脚、END/断开和心跳超时均关闭。显示的是使能状态，不是 HV 实测。\n'
            'GPIO4/5/8/9/15 为启动配置脚，外部电路需满足启动条件；可选 GPIO 仍需确认开发板实际引出及其他占用。',justify='left').pack(anchor='w',pady=8)
        self.reset()

    def edited(self,*_):
        if not self.filling:self.dirty=True

    def get(self):
        return checked_pins({k:255 if v.get()=='不使用' else int(v.get()) for k,v in self.variables.items()})

    def set(self,config,dirty=True):
        config=checked_pins(config);self.filling=True
        try:
            for k,v in config.items():self.variables[k].set('不使用' if v==255 else str(v))
        finally:self.filling=False
        self.dirty=dirty

    def buttons(self):
        state='normal' if self.supported else 'disabled'
        for b in (self.read_button,self.apply_button):b.configure(state=state)
        state='normal' if self.supported and self.actual and self.actual['boost']!=255 else 'disabled'
        for b in (self.on_button,self.off_button):b.configure(state=state)

    def reset(self):
        self.supported=False;self.actual=None;self.buttons()
        self.state.set('未读取；引脚配置及 BOOST 开关需要 ESP32C6Bringup 固件1.6。')

    def response(self,response):
        if 'protocol' in response and 'firmware' in response:
            self.supported=response.get('pin_config') is True;self.buttons()
            if not self.supported:self.state.set('此固件不支持可配置引脚/BOOST；请烧录 ESP32C6Bringup 1.6。')
        if response.get('pin_config_version')==1 and 'pins' in response:
            first=self.actual is None;self.actual=checked_pins(response['pins'])
            if first and not self.dirty:self.set(self.actual,dirty=False)
            self.buttons()
        elif self.supported and all(k in response for k in PIN_ORDER):
            # INFO polling also detects MCU resets / routing changed by another client.
            self.actual=checked_pins({k:response[k] for k in PIN_ORDER});self.buttons()
        if self.supported and self.actual and 'boost_enabled' in response:
            p=self.actual
            self.state.set('固件当前：'+ ' / '.join(f'{k.upper()}={v if v!=255 else "不使用"}' for k,v in p.items())+
                           ('\nBOOST：开启（非HV实测）' if response['boost_enabled'] else '\nBOOST：关闭'))

    def confirmed(self,request,response):
        if request.command not in ('PININFO','PINSET','BOOST'):return
        self.response(response)
        if request.command in ('PININFO','PINSET'):self.set(self.actual,dirty=False)

    def require_supported(self):
        if not self.supported:raise ValueError('当前固件不支持，请烧录 ESP32C6Bringup 1.6 并重新连接')

    def read(self):
        self.require_supported();self.app.submit('读取引脚',[Request('PININFO')])

    def apply(self):
        self.require_supported()
        if self.app.device_raw or any(self.app.device_running):raise ValueError('请先停止输出并结束专家会话，再应用引脚')
        p=self.get();self.app.submit('应用引脚',[Request('PINSET',tuple(p[k] for k in PIN_ORDER))])

    def switch(self,enabled):
        self.require_supported()
        if not self.actual or self.actual['boost']==255:raise ValueError('请先选择并应用 BOOST 引脚')
        if self.app.device_raw:raise ValueError('请先结束专家会话')
        if enabled:
            if any(self.app.device_running):raise ValueError('请先停止刺激输出')
            if self.get()!=self.actual:raise ValueError('引脚选项已修改，请先应用引脚配置')
        self.app.submit('开启 BOOST' if enabled else '关闭 BOOST',[Request('BOOST',(int(enabled),))])
