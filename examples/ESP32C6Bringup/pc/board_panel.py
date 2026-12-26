"""Capability-gated board peripherals, independent of NNC initialization."""
import tkinter as tk
from tkinter import ttk
from protocol import Request


def led_values(red, green, blue, brightness):
    try:
        vals = [int(str(v), 10) for v in (red, green, blue, brightness)]
    except ValueError:
        raise ValueError('RGB 和亮度必须为整数') from None
    if any(not 0 <= v <= 255 for v in vals[:3]) or not 0 <= vals[3] <= 100:
        raise ValueError('RGB 范围 0–255，亮度范围 0–100%')
    return tuple((v*vals[3]+50)//100 for v in vals[:3])


class BoardPanel(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=10)
        self.app = app
        self.led_supported = False
        self.state = tk.StringVar(value='连接后点击读取板载信息；旧固件不支持此页命令。')
        ttk.Button(self, text='读取板载信息 / 灯状态', command=lambda: app.submit('板载信息',[Request('BOARDINFO')])).pack(anchor='w')
        ttk.Label(self, textvariable=self.state, wraplength=1000).pack(anchor='w', pady=6)
        led = ttk.LabelFrame(self, text='可编程指示灯 · GPIO19 WSLED_DI', padding=8); led.pack(fill='x', pady=6)
        self.inputs = [tk.StringVar(value=v) for v in ('255','255','255','50')]
        row=ttk.Frame(led);row.pack(fill='x')
        for label, var, maximum in zip(('R','G','B','亮度 %'),self.inputs,(255,255,255,100)):
            ttk.Label(row,text=label).pack(side='left',padx=5)
            ttk.Spinbox(row,from_=0,to=maximum,textvariable=var,width=6).pack(side='left')
        self.apply_button=ttk.Button(row,text='应用灯光',state='disabled',command=lambda:app.guard(self.apply))
        self.apply_button.pack(side='left',padx=8)
        self.off_button=ttk.Button(row,text='关灯',state='disabled',command=lambda:app.guard(lambda:self.apply(off=True)))
        self.off_button.pack(side='left')
        self.led_state=tk.StringVar(value='当前灯光：未读取')
        ttk.Label(led,textvariable=self.led_state).pack(anchor='w',pady=5)
        ttk.Label(led,text='修改输入不发送命令。亮度按 RGB 码值缩放，非实测光通量；灯光不控制刺激输出或升压。').pack(anchor='w')
        for title, message in (
                ('IMU 读写','尚未接入：需要 IMU 型号、总线及引脚。确认后提供传感器读数和寄存器读写。'),
                ('电池 / 电量','电压：—    电量：—\n尚未接入：需要采样 GPIO 与分压参数，或电量计型号；未接入不显示为 0%。')):
            box=ttk.LabelFrame(self,text=title,padding=10);box.pack(fill='x',pady=8)
            ttk.Label(box,text=message,wraplength=1000).pack(anchor='w')

    def reset(self):
        self.led_supported=False
        self.apply_button.configure(state='disabled');self.off_button.configure(state='disabled')
        self.state.set('板载信息：未读取，请连接后读取板载信息')
        self.led_state.set('当前灯光：未读取')

    def rejected(self, request):
        if request.command in ('BOARDINFO','BOARDLED'):
            self.reset()
            self.state.set('固件拒绝板载命令：请核对是否为 ESP32C6ModuleBench，具体原因见日志。')

    def confirmed(self, request, response):
        if request.command not in ('BOARDINFO','BOARDLED'):return
        caps=response.get('capabilities',{})
        self.led_supported=(response.get('board_protocol')==1 and isinstance(caps,dict)
                            and caps.get('led') is True and response.get('led_pin')==19)
        state='normal' if self.led_supported else 'disabled'
        self.apply_button.configure(state=state);self.off_button.configure(state=state)
        self.state.set(f"板载协议={response.get('board_protocol','不支持')} · 固件={response.get('variant','未知')} · "
                       f"BOOST GPIO{response.get('boost_pin','—')}={response.get('boost_level','—')}（引脚电平，非高压实测）")
        rgb=response.get('led_rgb')
        if isinstance(rgb,list) and len(rgb)==3 and all(type(v) is int and 0<=v<=255 for v in rgb):
            self.led_state.set(f'固件记录的 RGB：{rgb[0]}, {rgb[1]}, {rgb[2]}（非光学测量）')
        else:self.led_state.set('灯光状态响应无效')

    def apply(self, off=False):
        if not self.led_supported:raise ValueError('请先读取板载信息并确认固件支持指示灯')
        rgb=(0,0,0) if off else led_values(*(v.get() for v in self.inputs))
        self.app.submit('指示灯',[Request('BOARDLED',rgb)])
