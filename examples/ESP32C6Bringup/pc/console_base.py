"""NNC6521 bench console. Run: python nnc6521_console.py (requires pyserial)."""
import argparse
from collections import deque
import json
from pathlib import Path
import queue
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

from protocol import (Request, WAVE_FIELDS, BEGIN_FIELDS, LEAD_FIELDS, defaults, values,
                      validate_wave, upload_requests, preset, generate_samples, self_test_requests)
from transport import SerialWorker
from ui_style import install_checkmarks
from wave_timing import TimingView
from wave_preview import WavePreview
from lead_settings import LeadSettings, settings_checked, peak_ua
from board_panel import BoardPanel
from pin_panel import PinPanel, checked_pins
from constant_current import ConstantCurrent
from current_pipeline import RAW,FACTORY,COMPAT,MODES,SOURCES,requests_for_current,fingerprint,response_description,target_ua
from clock_planner import preparation,range_text


def read_profile(path, kind):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or type(data.get('schema')) is not int or data['schema'] != 1:
        raise ValueError('不支持的文件格式或版本')
    legacy = 'kind' not in data and isinstance(data.get('waves'), list) and len(data['waves']) == 2
    if not legacy and data.get('kind') != kind:
        label = '系统设置' if kind == 'nnc6521-system-settings' else '波形'
        raise ValueError(f'请选择{label}文件；也支持旧版整套配置文件')
    return data, legacy


class Form(ttk.Frame):
    def __init__(self, parent, fields, columns=3):
        super().__init__(parent)
        self.fields = fields
        self.variables = {}
        self.checkbuttons = {}
        rows = (len(fields) + columns - 1) // columns
        for index, (key, label, default, low, high) in enumerate(fields):
            col, row = divmod(index, rows)
            cell = ttk.Frame(self, padding=(8, 3))
            cell.grid(row=row, column=col, sticky="ew")
            self.columnconfigure(col, weight=1)
            var = tk.StringVar(value=str(default)); self.variables[key] = var
            if high == 1 and low == 0:
                button = ttk.Checkbutton(cell, text=label, variable=var, onvalue="1", offvalue="0")
                button.pack(side="left"); self.checkbuttons[key] = button
            else:
                ttk.Label(cell, text=label, width=23).pack(side="left")
                if key == 'gain':
                    ttk.Combobox(cell, values=(1,2,4,8,16), state='readonly', textvariable=var, width=11).pack(side='right')
                else:
                    ttk.Spinbox(cell, from_=low, to=high, textvariable=var, width=11).pack(side="right")

    def get(self):
        try:
            config = {key: int(var.get(), 10) for key, var in self.variables.items()}
        except ValueError:
            raise ValueError("参数必须是十进制整数") from None
        values(self.fields, config)
        return config

    def set(self, config):
        values(self.fields, config)
        for key, var in self.variables.items(): var.set(str(config[key]))


class WavePanel(ttk.Frame):
    def __init__(self, parent, app, channel):
        super().__init__(parent, padding=8)
        self.app, self.channel = app, channel
        self.form = Form(self, WAVE_FIELDS); self.form.pack(fill="x")
        self.current_model=None
        current_row=ttk.Frame(self);current_row.pack(fill='x',pady=3)
        self.current_mode=tk.StringVar(value=RAW);self.target_current=tk.StringVar(value='2500');self.allow_clipping=tk.BooleanVar(value=False)
        ttk.Label(current_row,text='电流换算').pack(side='left')
        ttk.Combobox(current_row,textvariable=self.current_mode,values=MODES,state='readonly',width=25).pack(side='left',padx=5)
        ttk.Label(current_row,text='目标峰值 µA').pack(side='left');ttk.Entry(current_row,textvariable=self.target_current,width=10).pack(side='left')
        ttk.Checkbutton(current_row,text='允许截顶并报告实际模型值',variable=self.allow_clipping).pack(side='left',padx=8)
        self.current_notice=tk.StringVar(value='原始码按25.5µA/码标称换算；按电流配置请选出厂系数。')
        ttk.Label(self,textvariable=self.current_notice,foreground='#155e75').pack(anchor='w')
        row = ttk.Frame(self); row.pack(fill="x", pady=8)
        self.preset = ttk.Combobox(row, values=["双相脉冲", "正弦", "三角", "非对称", "AM 包络"], state="readonly", width=16)
        self.preset.set("双相脉冲"); self.preset.pack(side="left")
        ttk.Button(row, text="生成样点", command=lambda: app.guard(self.generate)).pack(side="left", padx=5)
        ttk.Button(row, text="刷新预览", command=lambda: app.guard(self.preview)).pack(side="left")
        ttk.Button(row, text="自定义形状…", command=lambda: app.guard(self.edit_shape)).pack(side="left", padx=6)
        ttk.Button(row, text="按物理量配置…", command=lambda: app.guard(self.edit_physical)).pack(side="left", padx=(0,6))
        ttk.Button(row, text="导入波形", command=lambda: app.guard(self.load_waveform)).pack(side="left")
        ttk.Button(row, text="导出波形", command=lambda: app.guard(self.save_waveform)).pack(side="left", padx=5)
        ttk.Button(row, text="校准电流配置…", command=lambda: app.guard(self.upload_calibrated)).pack(side="right", padx=5)
        ttk.Button(row, text=f"配置 CH{channel}（不启动）", command=lambda: app.guard(self.upload)).pack(side="right")
        ttk.Label(self, text="采样数组（十进制，逗号/空格分隔；1–128 点，非对称模式必须 128 点）").pack(anchor="w")
        self.samples = tk.Text(self, height=2, wrap="word", font=("Consolas", 10))
        self.samples.pack(fill="x", pady=4); self.samples.insert("1.0", "0, 40")
        self.timing = TimingView(self, self, lambda: len(self.read_samples()))
        self.timing.pack(fill='x', pady=4)
        self.samples.bind('<<Modified>>', self.samples_modified)
        self.samples.edit_modified(False)
        self.summary = tk.StringVar(value="配置预览，非实测波形")
        self.plot = WavePreview(self, self)
        self.plot.pack(fill='both', expand=True, pady=4)
        self.canvas = self.plot.canvas
        ttk.Label(self, textvariable=self.summary).pack(anchor="w")
        self.form.checkbuttons['asymmetric'].configure(command=lambda: app.guard(self.change_asymmetric))
        for v in (self.current_mode,self.target_current,self.allow_clipping):v.trace_add('write',lambda *_:self.preview())

    def samples_modified(self, event=None):
        if self.samples.edit_modified():
            self.samples.edit_modified(False)
            self.timing.schedule()
            self.plot.schedule()

    def change_asymmetric(self):
        enabled = self.form.variables['asymmetric'].get() == '1'
        converted = False
        try:
            config = self.form.get(); data = self.read_samples()
            if enabled and config['alternating']:
                raise ValueError('AM包络不能与非对称模式同时启用，请先取消AM')
            if enabled and len(data) != 128:
                half = [data[min(len(data)-1, i*len(data)//64)] for i in range(64)]
                data = half + half; converted = True
            self.set(config, data)
        except (ValueError, KeyError, TypeError):
            self.form.variables['asymmetric'].set('0' if enabled else '1')
            raise
        if converted:
            self.app.log_line(f'CH{self.channel}已转换为正负各64点；点间隔未变，请检查半周时长。尚未上传。')
        elif not enabled:
            self.app.log_line(f'CH{self.channel}已切回共用样点模式，数组保持原样；尚未上传。')

    def get(self):
        config = self.form.get()
        data = self.read_samples()
        model=self.confirmed_current_model(config,data)
        validate_wave(config, data, model['coefficient_na'] if model else None if self.current_mode.get()!=RAW else 25500)
        return config, data

    def current_intent(self):return self.current_mode.get(),self.target_current.get(),self.allow_clipping.get()

    def confirmed_current_model(self,config,data):
        m=self.current_model
        return m if m and self.current_mode.get()!=RAW and m['fingerprint']==fingerprint(config,data) and m.get('intent')==self.current_intent() else None

    def read_samples(self):
        try:
            data = [int(word, 10) for word in self.samples.get("1.0", "end").replace(",", " ").split()]
        except ValueError:
            raise ValueError("样点必须为十进制整数") from None
        if not 1 <= len(data) <= 128 or any(not 0 <= v <= 255 for v in data):
            raise ValueError('采样数组必须为1–128个整数，每点0–255')
        return data

    def set(self, config, data):
        validate_wave(config, data, None if self.current_mode.get()!=RAW else 25500)
        self.current_model=None
        self.form.set(config); self.samples.delete("1.0", "end")
        self.samples.insert("1.0", ", ".join(map(str, data))); self.preview()

    def generate(self):
        self.set(*generate_samples(self.preset.get(), self.form.get()))

    def save_waveform(self):
        config, data = self.get()
        path = filedialog.asksaveasfilename(parent=self, title=f'导出 CH{self.channel} 波形',
            initialdir=str(Path(__file__).resolve().parent), initialfile=f'ch{self.channel}_waveform.json',
            defaultextension='.json', filetypes=[('波形 JSON', '*.json')])
        if not path: return
        Path(path).write_text(json.dumps({'schema': 1, 'kind': 'nnc6521-waveform',
            'config': config, 'samples': data,'current':{'mode':self.current_mode.get(),'peak_ua':self.target_current.get(),'clip':self.allow_clipping.get()}}, ensure_ascii=False, indent=2), encoding='utf-8')
        self.app.log_line(f'CH{self.channel}界面波形已导出：{path}')
        return True

    def load_waveform(self):
        path = filedialog.askopenfilename(parent=self, title=f'导入波形到 CH{self.channel}',
            initialdir=str(Path(__file__).resolve().parent), filetypes=[('波形 / 旧配置 JSON', '*.json')])
        if not path: return
        data, legacy = read_profile(path, 'nnc6521-waveform')
        source = ''
        if legacy:
            channel = simpledialog.askinteger('选择旧配置中的波形',
                f'将导入到当前 CH{self.channel}。\n读取旧文件的哪一路？输入 1 或 2：',
                parent=self, initialvalue=self.channel, minvalue=1, maxvalue=2)
            if channel is None: return
            data = data['waves'][channel-1]; source = f'（旧文件 CH{channel}）'
        if not isinstance(data, dict) or not isinstance(data.get('config'), dict) or not isinstance(data.get('samples'), list):
            raise ValueError('波形文件必须包含 config 参数和 samples 数组')
        # Validate the complete target before changing any widgets.
        current=data.get('current',{'mode':RAW,'peak_ua':'2500','clip':False})
        if current.get('mode') not in MODES or type(current.get('clip')) is not bool:raise ValueError('无效电流配置')
        requests_for_current(self.channel,data['config'],data['samples'],current['mode'],current.get('peak_ua'),current['clip'])
        self.current_mode.set(current['mode']);self.target_current.set(current['peak_ua']);self.allow_clipping.set(current['clip'])
        self.set(data['config'], data['samples'])
        self.app.log_line(f'波形{source}已导入 CH{self.channel}：{path}；系统设置和另一路不变，尚未上传。')
        return True

    def edit_shape(self):
        if getattr(self, 'editor', None) is not None and self.editor.winfo_exists():
            self.editor.lift(); self.editor.focus_set(); return
        from wave_editor import WaveEditor
        self.editor = WaveEditor(self)

    def edit_physical(self):
        if getattr(self, 'physical_editor', None) is not None and self.physical_editor.winfo_exists():
            self.physical_editor.lift();self.physical_editor.focus_set();return
        from physical_config import PhysicalConfig
        self.physical_editor = PhysicalConfig(self)

    def edit_features(self):
        if getattr(self, 'feature_editor', None) is not None and self.feature_editor.winfo_exists():
            self.feature_editor.lift();self.feature_editor.focus_set();return
        from wave_features import WaveFeatures
        self.feature_editor = WaveFeatures(self)

    def upload(self):
        prefix=self.app.configuration_prefix()
        config, data = self.get()
        jobs=requests_for_current(self.channel,config,data,self.current_mode.get(),self.target_current.get(),self.allow_clipping.get())
        if (self.current_mode.get()==COMPAT or self.allow_clipping.get()) and not getattr(self.app,'current_pipeline_supported',False):
            raise ValueError('兼容回退/截顶需要固件1.7，请先升级')
        if self.app.submit(f"配置 CH{self.channel}", prefix+jobs):
            self.app.pending_auto_begin=any(r.command=='BEGIN' for r in prefix)
            self.app.pending_uploads[self.channel] = (dict(config), list(data))
            self.app.pending_wave_intents[self.channel] = self.current_intent()

    def upload_calibrated(self):
        self.app.configuration_prefix()
        config, data = self.get()
        if any(config[k] for k in ('positiveShift', 'negativeShift', 'positiveOffset', 'negativeOffset')):
            raise ValueError('校准电流配置要求正负右移和偏移为0，请先调整')
        if not max(data):
            raise ValueError('校准形状至少需要一个非零样点')
        peak = simpledialog.askinteger('出厂校准电流',
            '按完整形状配置峰值电流（µA，1000–100000）。\n仅配置，不启动。返回实际码值，预览采用本次系数模型，非实测。',
            parent=self, initialvalue=2500, minvalue=1000, maxvalue=min(100000, config['maxCurrentMicroamps']))
        if peak is None: return
        self.current_mode.set(FACTORY);self.target_current.set(str(peak));self.upload()

    def physical_current(self,peak):
        self.current_model=None
        if self.current_mode.get()!=COMPAT:self.current_mode.set(FACTORY)
        self.target_current.set(f'{peak:.0f}')
        self.current_notice.set('物理量目标已载入；上传时按所选系数换算。模型预览不是实测。')

    def preview(self):
        self.plot.refresh()


class Console:
    def __init__(self, root):
        self.root = root; root.title("NNC6521 · ESP32-C6 手动验证台")
        root.geometry("1320x950"); root.minsize(1120, 780)
        self.worker = None; self.events = queue.Queue(); self.logs = deque(maxlen=10000)
        self.connected = False
        self.dc_supported = False
        self.current_pipeline_supported=False
        self.lead_low_supported=False
        self.calibration_status=tk.StringVar(value='修调/电流系数：尚未读取')
        self.device_initialized = False; self.device_raw = False; self.device_running = [False, False]
        self.uploaded = {}; self.uploaded_intents={}; self.calibrated_peaks = {}; self.pending_uploads = {}; self.pending_wave_intents={}; self.applied_begin = None; self.applied_clock = None; self.pending_auto_begin=False
        self.closing = False
        style = ttk.Style(root); style.theme_use("clam")
        install_checkmarks(root, style)
        style.configure("TButton", padding=5); style.configure("TNotebook.Tab", padding=(14, 7))
        outer = ttk.Frame(root, padding=10); outer.pack(fill="both", expand=True)
        bar = ttk.Frame(outer); bar.pack(fill="x")
        ttk.Label(bar, text="串口").pack(side="left")
        self.ports = ttk.Combobox(bar, width=30); self.ports.pack(side="left", padx=6)
        ttk.Button(bar, text="刷新", command=self.refresh_ports).pack(side="left")
        self.connect_button = ttk.Button(bar, text="连接", command=lambda: self.guard(self.connect))
        self.connect_button.pack(side="left", padx=5)
        ttk.Button(bar, text="断开", command=self.disconnect).pack(side="left")
        tk.Button(bar, text="停止输出 / END", bg="#af273c", fg="white", command=self.stop, padx=15).pack(side="right")
        self.connection = tk.StringVar(value="未连接 · 连接不会初始化或启动芯片")
        ttk.Label(outer,textvariable=self.calibration_status,foreground='#155e75').pack(anchor='w')
        ttk.Label(outer, textvariable=self.connection).pack(anchor="w", pady=5)
        control = ttk.Frame(outer); control.pack(fill="x", pady=5)
        self.duration = tk.StringVar(value="500")
        ttk.Label(control, text="单次输出 ms（1–30000）").pack(side="left")
        ttk.Entry(control, textvariable=self.duration, width=8).pack(side="left", padx=5)
        for channel, label in ((1,"启动 CH1"),(2,"启动 CH2"),(3,"同步启动"),(4,"独立启动两路")):
            ttk.Button(control, text=label, command=lambda ch=channel: self.guard(lambda: self.start(ch))).pack(side="left", padx=3)
        for channel in (1, 2):
            ttk.Button(control, text=f"停止 CH{channel}", command=lambda ch=channel: self.submit("停止通道", [Request("STOP", (ch,))])).pack(side="left", padx=3)
        ttk.Label(outer, text="仅用于假负载台架测试；新版保护停止输出并保留配置。红色 END 后需重新初始化和配置。").pack(anchor="w")
        self.state = tk.StringVar(value="状态：未读取")
        ttk.Label(outer, textvariable=self.state, foreground="#155e75").pack(anchor="w", pady=5)
        tabs = self.tabs = ttk.Notebook(outer); tabs.pack(fill="both", expand=True)
        base = ttk.Frame(tabs, padding=10); tabs.add(base, text="连接 / 时钟")
        self.begin_form = Form(base, BEGIN_FIELDS, columns=2); self.begin_form.pack(fill="x")
        ttk.Button(base, text="初始化芯片（输出关闭）", command=lambda: self.guard(self.begin)).pack(anchor="w", pady=10)
        self.clock_form = Form(base, [("divider", "分频指数 n /2^n",0,0,7),("output","内部时钟输出",0,0,1),("us","换算时间 µs",100,0,0xFFFFFFFF)], columns=2)
        self.auto_prepare=tk.BooleanVar(value=True)
        ttk.Checkbutton(base,text='配置波形/恒流时自动完成必要的初始化和时钟写入（不启动输出）',variable=self.auto_prepare,command=self.clock_status).pack(anchor='w')
        self.clock_state=tk.StringVar();ttk.Label(base,textvariable=self.clock_state,wraplength=1050,foreground='#155e75').pack(anchor='w',pady=4)
        for var in [*self.begin_form.variables.values(),self.clock_form.variables['divider'],self.clock_form.variables['output']]:var.trace_add('write',lambda *_:self.clock_status())
        self.clock_status()
        self.clock_form.pack(fill="x")
        ttk.Button(base, text="设置分频 / 时钟输出", command=lambda: self.guard(self.clock)).pack(anchor="w", pady=5)
        ttk.Button(base, text="时间换算", command=lambda: self.guard(lambda: self.submit("时间换算", [Request("TICKS", (self.clock_form.get()["us"],))]))).pack(anchor="w")
        ttk.Label(base, text="源时钟参数只参与换算，CLKSEL / HSE_CLK 仍需硬件接线。\n本例使用 ESP32-C6 硬件 SPI 和 CH343 USB-UART，串口 115200。\n初始化和上传波形保持输出关闭；实际输出需单独解锁并启动。", justify="left").pack(anchor="w", pady=12)
        self.waves = [WavePanel(tabs, self, ch) for ch in (1, 2)]
        for index, panel in enumerate(self.waves): tabs.add(panel, text=f"CH{index+1} 波形")
        self.dc_panel = ConstantCurrent(tabs, self); tabs.add(self.dc_panel, text='恒流测试')
        self.pin_panel = PinPanel(tabs, self); tabs.add(self.pin_panel, text='引脚 / BOOST')
        detect = ttk.Frame(tabs, padding=8); tabs.add(detect, text="检测 / 中断")
        detection_tabs = ttk.Notebook(detect); detection_tabs.pack(fill='both', expand=True)
        detect = ttk.Frame(detection_tabs, padding=4); detection_tabs.add(detect, text='电极脱落')
        lead_canvas = tk.Canvas(detect, highlightthickness=0)
        lead_scroll = ttk.Scrollbar(detect, orient='vertical', command=lead_canvas.yview)
        lead_scroll.pack(side='right', fill='y'); lead_canvas.pack(side='left', fill='both', expand=True)
        lead_canvas.configure(yscrollcommand=lead_scroll.set)
        detect = ttk.Frame(lead_canvas)
        lead_window = lead_canvas.create_window((0, 0), window=detect, anchor='nw')
        detect.bind('<Configure>', lambda event: lead_canvas.configure(scrollregion=lead_canvas.bbox('all')))
        lead_canvas.bind('<Configure>', lambda event: lead_canvas.itemconfigure(lead_window, width=event.width))
        self.lead_form = Form(detect, LEAD_FIELDS); self.lead_form.pack(fill="x")
        self.lead_settings = LeadSettings(detect, self); self.lead_settings.pack(fill='x')
        ttk.Button(detect, text="配置脱落检测", command=lambda: self.guard(self.lead_settings.configure)).pack(anchor="w", pady=5)
        detect = ttk.Frame(detection_tabs, padding=4); detection_tabs.add(detect, text='低压 / 波形中断')
        self.lvd_form = Form(detect, [("enabled","低压检测使能",1,0,1),("threshold","阈值码 0..4",4,0,4),("irq","低压中断使能",1,0,1)])
        self.lvd_form.pack(fill="x")
        ttk.Label(detect, text="LVD仅设置原始码0–4，不代表已确认的电压。厂商2026-12-10在官方板复现3.3V下码0/1不触发、2/3/4触发；阈值电压与迟滞待厂商确认。", wraplength=900).pack(anchor="w")
        ttk.Button(detect, text="配置低压检测", command=lambda: self.guard(lambda: self.submit("低压检测", [Request("LVD", tuple(self.lvd_form.get().values()))]))).pack(anchor="w", pady=5)
        self.irq_form = Form(detect, [("channel","波形中断通道",1,1,2),("enabled","波形中断使能",1,0,1),("first","第一地址",1,0,127),("second","第二地址",127,0,127),("count","波形计数阈值",2,0,255)])
        self.irq_form.pack(fill="x")
        ttk.Button(detect, text="配置波形中断", command=lambda: self.guard(lambda: self.submit("波形中断", [Request("WIRQ", tuple(self.irq_form.get().values()))]))).pack(anchor="w", pady=5)
        clear = ttk.Frame(detect); clear.pack(fill="x")
        for label, args in (("清低压",(0,)),("清脱落",(1,)),("CH1 清第一",(2,1,1,0)),("CH1 清第二",(2,1,0,1)),("CH2 清第一",(2,2,1,0)),("CH2 清第二",(2,2,0,1))):
            ttk.Button(clear, text=label, command=lambda a=args: self.submit("清中断", [Request("CLEAR", a)])).pack(side="left", padx=2)
        expert = ttk.Frame(tabs, padding=10); tabs.add(expert, text="寄存器 / 自检")
        self.board_panel = BoardPanel(tabs, self); tabs.add(self.board_panel, text='板载外设 / 电量 / 指示灯')
        self.reg_form = Form(expert, [("bank","Bank 0通用/1波形",0,0,1),("address","寄存器地址（十进制）",2,0,255),("value","写入值（十进制）",0,0,255)])
        self.reg_form.pack(fill="x")
        ttk.Button(expert, text="读寄存器", command=lambda: self.guard(self.read_register)).pack(anchor="w", pady=5)
        self.raw_allowed = tk.BooleanVar(value=False)
        ttk.Checkbutton(expert, text="专家模式：允许原始写入（可能直接使能输出；连续会话，到期关闭 CHIP_EN）", variable=self.raw_allowed).pack(anchor="w", pady=5)
        ttk.Button(expert, text="在当前专家会话中写入", command=lambda: self.guard(self.write_register)).pack(anchor="w")
        ttk.Separator(expert).pack(fill="x", pady=15)
        ttk.Button(expert, text="运行寄存器 / 配置自检（不启动输出，覆盖当前配置）", command=lambda: self.submit("配置自检", self_test_requests())).pack(anchor="w")
        ttk.Label(expert, text="自检覆盖：时钟分频、时间换算、双通道波形上传、非对称、AM、倍率、缩放/偏移、\n放电配置、检测及中断寄存器。结束后关闭芯片。\n通过仅代表通信和可读回配置通过，不代表实测波形、电流或保护触发通过。", justify="left").pack(anchor="w", pady=10)
        row = ttk.Frame(outer); row.pack(fill="x", pady=5)
        for text, fn in (("导出系统设置", self.save_system_settings),("导入系统设置", self.load_system_settings),("导出日志", self.export_log)):
            ttk.Button(row, text=text, command=lambda f=fn: self.guard(f)).pack(side="left", padx=3)
        self.progress = tk.StringVar(value="就绪")
        ttk.Label(row, textvariable=self.progress).pack(side="right")
        self.log = tk.Text(outer, height=7, state="disabled", wrap="word", font=("Consolas", 9))
        self.log.pack(fill="x")
        self.refresh_ports(); root.after(50, self.drain)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    def guard(self, function, silent=False):
        try: function()
        except (ValueError, KeyError, TypeError, OSError) as exc:
            if not silent: messagebox.showerror("参数或操作错误", str(exc), parent=self.root)

    def refresh_ports(self):
        try:
            from serial.tools import list_ports
            ports = [p.device for p in list_ports.comports()]
            self.ports["values"] = ports
            if ports and not self.ports.get(): self.ports.set(ports[0])
        except ImportError:
            self.connection.set("缺少 pyserial：pip install -r requirements.txt")

    def connect(self):
        if self.worker and self.worker.is_alive(): raise ValueError("已有连接，请先断开")
        if not self.ports.get().strip(): raise ValueError("请选择或输入串口")
        while not self.events.empty():
            try: self.events.get_nowait()
            except queue.Empty: break
        self.connected = False; self.dc_supported = False; self.reset_device_state()
        self.board_panel.reset()
        self.pin_panel.reset()
        self.worker = SerialWorker(self.ports.get().strip(), lambda k, v: self.events.put((k, v)))
        self.worker.start(); self.connection.set("正在连接，等待固件 HELLO…")

    def submit(self, name, requests):
        if not self.connected or not self.worker or not self.worker.is_alive():
            messagebox.showinfo("未连接", "请先连接串口并等待固件确认", parent=self.root); return False
        if not requests:return False
        first=requests[0].command
        reason=None
        if first in ('BEGIN','CLOCK','WRESET','LEAD','LVD','WIRQ','ARM','RAWARM') and (self.device_raw or any(self.device_running)):
            reason='请先结束专家会话或停止当前输出'
        elif first in ('CLOCK','WRESET','LEAD','LVD','WIRQ','ARM','RAWARM','TICKS','STATUS','CLEAR') and not self.device_initialized:
            reason='请先初始化芯片'
        elif first=='READ' and not (self.device_initialized or self.device_raw):reason='请先初始化芯片'
        if reason:
            messagebox.showinfo('操作条件',reason,parent=self.root);return False
        if not self.worker.submit(name, requests):
            messagebox.showinfo("操作进行中", "请等待当前操作完成；需要中止时点击红色停止输出 / END。", parent=self.root)
            return False
        return True

    def reset_device_state(self):
        if hasattr(self,'dc_panel'): self.dc_panel.invalidate()
        self.device_initialized = False; self.device_raw = False; self.device_running = [False, False]
        self.uploaded.clear(); self.calibrated_peaks.clear(); self.pending_uploads.clear(); self.applied_begin = None; self.applied_clock = None
        self.uploaded_intents.clear()
        self.pending_wave_intents.clear()
        self.pending_auto_begin=False
        self.lead_settings.applied.set('芯片检测配置：尚未由本窗口确认写入')
        self.calibration_status.set('修调/电流系数：尚未读取')
        for panel in getattr(self,'waves',[]):panel.current_model=None;panel.preview()
        self.clock_status()

    def on_command(self, request, response):
        self.board_panel.confirmed(request, response)
        self.pin_panel.confirmed(request, response)
        cmd, args = request.command, request.args
        if cmd == 'PINSET' and response.get('changed'):
            self.reset_device_state()
            if hasattr(self,'load_ok'):self.load_ok.set(False)
            self.log_line('引脚已改变，BOOST关闭；请按新接线初始化、重新配置波形。')
        if cmd == 'BEGIN':
            pending=self.pending_uploads.copy() if self.pending_auto_begin else {}
            intents=self.pending_wave_intents.copy() if self.pending_auto_begin else {}
            dc_pending=self.dc_panel.pending if self.pending_auto_begin else None
            self.reset_device_state(); self.device_initialized = True
            self.pending_uploads.update(pending);self.pending_wave_intents.update(intents)
            if dc_pending:self.dc_panel.pending=dc_pending
            self.applied_begin = tuple(args); self.applied_clock = (0, 0)
        elif cmd in ('END', 'RESET', 'RAWARM'):
            self.reset_device_state(); self.device_raw = cmd == 'RAWARM'
        elif cmd == 'CLOCK': self.applied_clock = tuple(args)
        elif cmd == 'LEAD': self.lead_settings.confirmed(args)
        elif cmd in ('WRESET', 'DATA', 'WAVE'):
            self.uploaded.pop(args[0], None); self.calibrated_peaks.pop(args[0], None)
        elif cmd == 'APPLY' and args[0] in self.pending_uploads:
            self.uploaded[args[0]] = self.pending_uploads.pop(args[0])
            self.waves[args[0]-1].current_model=None
            self.uploaded_intents[args[0]]=self.pending_wave_intents.pop(args[0],self.waves[args[0]-1].current_intent())
        elif cmd == 'CALINFO':
            layouts = {0: '未知', 1: '旧布局', 2: '新布局'}
            sources = {0: '未加载', 1: '默认修调', 2: '硬件装载', 3: 'OTP副本'}
            status=f"{layouts.get(response['layout'])}；{sources.get(response['trim_source'])} {response.get('trim',[])}；"+'；'.join(f"CH{ch}: {SOURCES.get(response.get('source'+str(ch),1 if response['valid'+str(ch)] else 0))}，处理点数{response.get('repaired'+str(ch),0)}" for ch in (1,2))
            self.calibration_status.set(status);self.log_line(status)
        elif cmd == 'CALAPPLY' and args[0] in self.pending_uploads:
            config, submitted_data = self.pending_uploads.pop(args[0])
            panel=self.waves[args[0]-1]
            intent=self.pending_wave_intents.pop(args[0],None)
            unchanged=True
            if intent is not None:
                try:unchanged=panel.get()==(config,submitted_data) and panel.current_intent()==intent
                except (ValueError,TypeError):unchanged=False
            config['gain'] = response['gain']
            data = response['samples']
            confirmed_intent=(COMPAT if len(args)>3 and args[3] else FACTORY,str(args[2]),bool(len(args)>4 and args[4]))
            if unchanged:
                panel.current_mode.set(confirmed_intent[0]);panel.target_current.set(confirmed_intent[1]);panel.allow_clipping.set(confirmed_intent[2])
                panel.set(config, data)
                panel.current_model=dict(response,fingerprint=fingerprint(config,data),intent=confirmed_intent)
            else:
                panel.current_model=None
                self.log_line(f'CH{args[0]}上传期间界面已修改，保留新草稿；启动前需重新配置。')
            panel.preview()
            self.uploaded[args[0]] = (dict(config), list(data))
            self.uploaded_intents[args[0]]=confirmed_intent
            self.calibrated_peaks[args[0]] = max(data)*config['gain']*response['coefficient_na']/1000
            self.log_line(f"CH{args[0]}："+response_description(response))
        elif cmd in ('START', 'DCSTART'):
            self.device_running = [args[0] != 2, args[0] != 1]
        self.dc_panel.confirmed(request, response)
        self.clock_status()

    def on_response(self, response):
        self.pin_panel.response(response)
        if 'firmware' in response and 'protocol' in response:
            self.lead_low_supported = response.get('lead_low') is True
            self.dc_supported = response.get('continuous_dc') is True
            self.current_pipeline_supported=response.get('current_pipeline')==1
        self.dc_panel.response(response)
        if response.get('event') == 'shutdown': self.reset_device_state()
        if 'initialized' in response:
            if not response['initialized']: self.reset_device_state()
            self.device_initialized = bool(response['initialized']); self.device_raw = bool(response.get('raw'))
        if 'running1' in response:
            self.device_running = [bool(response['running1']), bool(response['running2'])]

    def require_managed_idle(self):
        if not self.connected: raise ValueError('请先连接并等待固件确认')
        if self.device_raw: raise ValueError('当前处于专家会话，请先点击“结束会话 / 关闭芯片”，再初始化芯片')
        if not self.device_initialized: raise ValueError('芯片尚未初始化或已关闭。请在“连接 / 时钟”页点击“初始化芯片（输出关闭）”，然后重新配置波形')
        if any(self.device_running): raise ValueError('请先停止当前输出')

    def configuration_prefix(self, manual_clock=False):
        if not self.connected:raise ValueError('请先连接并等待固件确认')
        if self.device_raw:raise ValueError('当前处于专家会话，请先结束专家会话；自动配置不会覆盖专家操作')
        if any(self.device_running):raise ValueError('请先停止当前输出，再配置波形或时钟')
        jobs=preparation(self.begin_form.get(),self.clock_form.get(),self.device_initialized,self.applied_begin,self.applied_clock)
        if jobs and not self.auto_prepare.get() and not manual_clock:raise ValueError('初始化或时钟尚未同步；可勾选“配置时自动完成初始化和时钟写入”，再配置波形')
        return jobs

    def clock_status(self):
        try:
            b=self.begin_form.get();c=self.clock_form.get()
            jobs=preparation(b,c,self.device_initialized,self.applied_begin,self.applied_clock)
            action=('需初始化（会清除已上传配置）并同步时钟' if any(r.command=='BEGIN' for r in jobs) else '仅需同步分频/输出位，无需复位' if jobs else '时钟参数已同步')
            self.clock_state.set(action+'。'+('点击配置波形时自动完成。' if jobs and self.auto_prepare.get() else '')+'\n'+range_text(b['sourceHz'],c['divider'])+' 源频率为换算依据，不会自动改变HSI修调。')
        except (ValueError,AttributeError):
            if hasattr(self,'clock_state'):self.clock_state.set('请填写有效的时钟参数；不会发送不完整配置。')

    def check_start_configuration(self, channel):
        self.require_managed_idle()
        if tuple(values(BEGIN_FIELDS, self.begin_form.get())) != self.applied_begin:
            raise ValueError('初始化参数已修改，请重新初始化并上传波形')
        clock = self.clock_form.get()
        if (clock['divider'], clock['output']) != self.applied_clock:
            raise ValueError('时钟参数尚未写入，请点击“设置分频 / 时钟输出”')
        for ch in ((1,) if channel == 1 else (2,) if channel == 2 else (1, 2)):
            if ch in self.uploaded_intents and self.uploaded_intents[ch]!=self.waves[ch-1].current_intent():
                raise ValueError(f'CH{ch}电流目标或换算方式已修改，请重新配置')
            if self.uploaded.get(ch) != self.waves[ch-1].get():
                raise ValueError(f'CH{ch}尚未配置或界面参数已修改，请先点击“配置 CH{ch}（不启动）”')

    def begin(self):
        self.submit("初始化", [Request("BEGIN", tuple(values(BEGIN_FIELDS, self.begin_form.get()))),Request('CALINFO')])

    def clock(self):
        config = self.clock_form.get();jobs=self.configuration_prefix(manual_clock=True) or [Request("CLOCK", (config["divider"], config["output"]))]
        self.submit("时钟配置（不启动）", jobs)

    def start(self, channel):
        duration = int(self.duration.get(), 10)
        if not 1 <= duration <= 30000: raise ValueError("单次输出必须为 1..30000 ms")
        self.check_start_configuration(channel)
        self.submit("启动输出", self.lead_settings.before_start(channel) + [Request("START", (channel, duration))])

    def stop(self):
        if self.worker: self.worker.stop_output()

    def disconnect(self):
        self.connected = False
        self.dc_supported = False
        self.board_panel.reset()
        self.pin_panel.reset()
        if self.worker: self.worker.close()

    def read_register(self):
        config = self.reg_form.get(); self.submit("寄存器读", [Request("READ", (config["bank"], config["address"]))])

    def write_register(self):
        if not self.raw_allowed.get(): raise ValueError("先勾选专家原始写入选项")
        config = self.reg_form.get()
        self.submit("原始写入", [Request("RAWARM"), Request("WRITE", tuple(config.values())), Request("READ", (config["bank"], config["address"]))])

    def log_line(self, text):
        line = time.strftime("%H:%M:%S") + " " + text
        self.logs.append(line)
        self.log.configure(state="normal"); self.log.insert("end", line + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 400: self.log.delete("1.0", "100.0")
        self.log.see("end"); self.log.configure(state="disabled")

    def drain(self):
        for _ in range(200):
            try: kind, value = self.events.get_nowait()
            except queue.Empty: break
            if kind == "connected": self.connected = True; self.connection.set(f"已连接 {value} · 初始化后再配置芯片")
            if kind == "disconnected":
                self.dc_supported = False
                self.connected = False; self.reset_device_state()
                self.board_panel.reset()
                self.pin_panel.reset()
                self.connection.set(str(value)); self.state.set("状态：已断开；故障时以硬件输出检查为准")
            if kind == 'command_done': self.on_command(*value); continue
            if kind == 'command_rejected':
                self.dc_panel.pending = None
                self.board_panel.rejected(value)
                # APPLY clears the firmware's applied flag even when validation fails.
                if value.command in ('APPLY', 'CALAPPLY'):
                    self.uploaded.pop(value.args[0], None); self.calibrated_peaks.pop(value.args[0], None)
                self.pending_uploads.clear(); self.pending_wave_intents.clear();self.pending_auto_begin=False
                continue
            if kind == 'rx': self.on_response(value)
            if kind == "progress": self.progress.set(value); continue
            if kind == "rx" and "analog" in value:
                self.state.set(f"CH1运行={value['running1']} CH2运行={value['running2']} | 低压={value['analog'] & 1} 脱落={value['lead'] & 1} | 波形IRQ=0x{value['wave1']:02X} / 0x{value['wave2']:02X} | 已配置={value['applied1']}/{value['applied2']}")
            if kind == "rx" and value.get("event") == "shutdown":
                reason = value.get('reason', '')
                label = {'lead_off':'电极脱落检测触发', 'low_voltage':'低压检测触发',
                         'low_voltage_and_lead_off':'低压与脱落检测同时触发',
                         'status_read_failed':'状态读取失败'}.get(reason, reason)
                detail = '；停机前状态=' + str(value['fault']) if value.get('fault') else ''
                self.state.set('输出关闭：' + label + detail + '；重新初始化后才能启动')
            if kind == "rx" and value.get("event") == "stopped":
                if value.get('protection'):
                    reason = {'lead_off':'电极脱落', 'low_voltage':'低压', 'low_voltage_and_lead_off':'低压与脱落',
                              'heartbeat_timeout':'心跳超时'}.get(value.get('reason'), value.get('reason'))
                    self.state.set(f'保护停止输出：{reason}；配置保留，处理原因并清中断后可手动启动')
                else: self.state.set("本次输出完成，配置已保留；可再次点击启动")
            if kind == "done": self.progress.set(value + "：完成")
            if kind == "error":
                self.dc_panel.pending = None
                self.pending_uploads.clear(); self.pending_wave_intents.clear();self.pending_auto_begin=False
                self.progress.set("错误：" + str(value))
            if kind == "cancelled": self.progress.set(str(value))
            # Keep heartbeat traffic out of the visible log; state/status remains logged.
            if kind == "tx" and " HB" in value: continue
            if kind == "rx" and set(value) == {"id", "ok"}: continue
            self.log_line(f"{kind}: {json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value}")
        if not self.closing: self.root.after(50, self.drain)

    def save_system_settings(self):
        duration = int(self.duration.get())
        if not 1 <= duration <= 30000: raise ValueError('输出时长必须为1–30000ms')
        config = {"schema": 1, "kind": "nnc6521-system-settings", "begin": self.begin_form.get(), "clock": self.clock_form.get(),
                  "lead": self.lead_form.get(), "lvd": self.lvd_form.get(), "irq": self.irq_form.get(),
                  "lead_settings": self.lead_settings.get(),
                  "duration_ms": duration, "pins": self.pin_panel.get()}
        path = filedialog.asksaveasfilename(parent=self.root, title='导出系统设置（不含波形）', initialfile='system_settings.json', initialdir=str(Path(__file__).resolve().parent), defaultextension=".json", filetypes=[("系统设置 JSON", "*.json")])
        if path: Path(path).write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_system_settings(self):
        path = filedialog.askopenfilename(parent=self.root, title='导入系统设置（不改变波形）', initialdir=str(Path(__file__).resolve().parent), filetypes=[("系统设置 / 旧配置 JSON", "*.json")])
        if not path: return
        config, _ = read_profile(path, 'nnc6521-system-settings')
        forms = ((self.begin_form,"begin"),(self.clock_form,"clock"),(self.lead_form,"lead"),(self.lvd_form,"lvd"),(self.irq_form,"irq"))
        if isinstance(config.get('lead'), dict) and 'low' not in config['lead']:
            lead = config['lead']
            lead['low'] = lead.get('threshold') if lead.get('mode') == 2 else 16
        for form, key in forms:
            if not isinstance(config.get(key), dict): raise ValueError(f'系统设置缺少有效的 {key} 参数')
            values(form.fields, config[key])
        if type(config.get("duration_ms")) is not int or not 1 <= config["duration_ms"] <= 30000: raise ValueError("无效输出时长")
        lead_settings = settings_checked(config.get('lead_settings', {}))
        pins = checked_pins(config['pins']) if 'pins' in config else None
        for form, key in forms: form.set(config[key])
        if pins is not None:self.pin_panel.set(pins)
        self.lead_settings.set(lead_settings)
        self.duration.set(str(config["duration_ms"]))
        self.log_line(f"系统设置已导入：{path}；CH1/CH2波形和许可开关不变，尚未发送至芯片。")
        return True

    def export_log(self):
        path = filedialog.asksaveasfilename(initialdir=str(Path(__file__).resolve().parent), defaultextension=".log")
        if path: Path(path).write_text("\n".join(self.logs), encoding="utf-8")

    def on_close(self):
        self.closing = True; self.disconnect()
        # Let the worker send END before exiting; never block Tk's event loop.
        def wait_closed():
            if self.worker and self.worker.is_alive(): self.root.after(50, wait_closed)
            else: self.root.destroy()
        wait_closed()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-test", action="store_true", help="Build GUI and validate presets without opening a serial port")
    args = parser.parse_args()
    root = tk.Tk()
    if args.smoke_test: root.withdraw()
    app = Console(root)
    if args.smoke_test:
        for panel in app.waves:
            for name in ("双相脉冲", "正弦", "三角", "非对称", "AM 包络"): panel.set(*preset(name))
        root.update_idletasks(); root.destroy(); print("PASS: GUI constructed and all waveform presets validated; no serial port opened")
    else: root.mainloop()


if __name__ == "__main__":
    main()
