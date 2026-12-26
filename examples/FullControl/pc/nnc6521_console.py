"""NNC6521 bench console. Run: python nnc6521_console.py (requires pyserial)."""
import argparse
from collections import deque
import json
from pathlib import Path
import queue
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from protocol import (Request, WAVE_FIELDS, BEGIN_FIELDS, LEAD_FIELDS, defaults, values,
                      validate_wave, upload_requests, preset, self_test_requests)
from transport import SerialWorker


class Form(ttk.Frame):
    def __init__(self, parent, fields, columns=3):
        super().__init__(parent)
        self.fields = fields
        self.variables = {}
        rows = (len(fields) + columns - 1) // columns
        for index, (key, label, default, low, high) in enumerate(fields):
            col, row = divmod(index, rows)
            cell = ttk.Frame(self, padding=(8, 3))
            cell.grid(row=row, column=col, sticky="ew")
            self.columnconfigure(col, weight=1)
            var = tk.StringVar(value=str(default)); self.variables[key] = var
            if high == 1 and low == 0:
                ttk.Checkbutton(cell, text=label, variable=var, onvalue="1", offvalue="0").pack(side="left")
            else:
                ttk.Label(cell, text=label, width=23).pack(side="left")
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
        row = ttk.Frame(self); row.pack(fill="x", pady=8)
        self.preset = ttk.Combobox(row, values=["双相脉冲", "正弦", "三角", "非对称", "AM 包络"], state="readonly", width=16)
        self.preset.set("双相脉冲"); self.preset.pack(side="left")
        ttk.Button(row, text="生成样点", command=lambda: app.guard(self.generate)).pack(side="left", padx=5)
        ttk.Button(row, text="刷新预览", command=lambda: app.guard(self.preview)).pack(side="left")
        ttk.Button(row, text=f"配置 CH{channel}（不启动）", command=lambda: app.guard(self.upload)).pack(side="right")
        ttk.Label(self, text="采样数组（十进制，逗号/空格分隔；1–128 点，非对称模式必须 128 点）").pack(anchor="w")
        self.samples = tk.Text(self, height=4, wrap="word", font=("Consolas", 10))
        self.samples.pack(fill="x", pady=4); self.samples.insert("1.0", "0, 40")
        self.canvas = tk.Canvas(self, height=170, background="#101f30", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, pady=4)
        self.canvas.bind("<Configure>", lambda event: self.app.guard(self.preview, silent=True))
        self.summary = tk.StringVar(value="配置预览，非实测波形")
        ttk.Label(self, textvariable=self.summary).pack(anchor="w")

    def get(self):
        config = self.form.get()
        try:
            data = [int(word, 10) for word in self.samples.get("1.0", "end").replace(",", " ").split()]
        except ValueError:
            raise ValueError("样点必须为十进制整数") from None
        validate_wave(config, data)
        return config, data

    def set(self, config, data):
        validate_wave(config, data)
        self.form.set(config); self.samples.delete("1.0", "end")
        self.samples.insert("1.0", ", ".join(map(str, data))); self.preview()

    def generate(self): self.set(*preset(self.preset.get()))

    def upload(self):
        config, data = self.get()
        self.app.submit(f"配置 CH{self.channel}", upload_requests(self.channel, config, data))

    def preview(self):
        config, data = self.get()
        w, h = max(self.canvas.winfo_width(), 500), max(self.canvas.winfo_height(), 140)
        self.canvas.delete("all")
        self.canvas.create_line(20, h/2, w-20, h/2, fill="#667788")
        self.canvas.create_text(25, 15, anchor="w", text="样点幅值预览（非示波器采集；AM 显示包络）", fill="#c7d9eb")
        peak = 0.0
        for phase, color, sign in (("positive", "#4fe1b0", 1), ("negative", "#ffc36d", -1)):
            if not config[phase + "Enabled"]: continue
            phase_data = data
            if config["asymmetric"]: phase_data = data[:64] if phase == "positive" else data[64:]
            amplitudes = [((v >> config[phase + "Shift"]) + config[phase + "Offset"]) * config["gain"] * 25.5 for v in phase_data]
            peak = max(peak, max(amplitudes))
            scale = max(1, config["maxCurrentMicroamps"])
            points = []
            for i, amplitude in enumerate(amplitudes):
                points.extend([25+(w-50)*i/max(1, len(amplitudes)-1), h/2-sign*(h/2-30)*amplitude/scale])
            if len(points) == 2: points += [w-25, points[1]]
            self.canvas.create_line(*points, fill=color, width=2)
        self.summary.set(f"{len(data)} 点 · 标称峰值 {peak:.1f} µA · 实际电流、相位与载波需外部仪器测量")


class Console:
    def __init__(self, root):
        self.root = root; root.title("NNC6521 实验台 · FullControl 0.2.0")
        root.geometry("1180x900"); root.minsize(1050, 780)
        self.worker = None; self.events = queue.Queue(); self.logs = deque(maxlen=10000)
        self.closing = False
        style = ttk.Style(root); style.theme_use("clam")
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
        ttk.Label(outer, textvariable=self.connection).pack(anchor="w", pady=5)
        control = ttk.Frame(outer); control.pack(fill="x", pady=5)
        self.duration = tk.StringVar(value="500")
        ttk.Label(control, text="单次输出 ms（1–30000）").pack(side="left")
        ttk.Entry(control, textvariable=self.duration, width=8).pack(side="left", padx=5)
        for channel, label in ((1,"启动 CH1"),(2,"启动 CH2"),(3,"同步启动"),(4,"独立启动两路")):
            ttk.Button(control, text=label, command=lambda ch=channel: self.guard(lambda: self.start(ch))).pack(side="left", padx=3)
        for channel in (1, 2):
            ttk.Button(control, text=f"停止 CH{channel}", command=lambda ch=channel: self.submit("停止通道", [Request("STOP", (ch,))])).pack(side="left", padx=3)
        ttk.Label(outer, text="仅用于假负载台架测试；固件 1.5 秒心跳超时停机。红色 END 后需要重新初始化和配置。").pack(anchor="w")
        self.state = tk.StringVar(value="状态：未读取")
        ttk.Label(outer, textvariable=self.state, foreground="#155e75").pack(anchor="w", pady=5)
        tabs = ttk.Notebook(outer); tabs.pack(fill="both", expand=True)
        base = ttk.Frame(tabs, padding=10); tabs.add(base, text="连接 / 时钟")
        self.begin_form = Form(base, BEGIN_FIELDS, columns=2); self.begin_form.pack(fill="x")
        ttk.Button(base, text="初始化芯片（输出关闭）", command=lambda: self.guard(self.begin)).pack(anchor="w", pady=10)
        self.clock_form = Form(base, [("divider", "分频指数 n /2^n",0,0,7),("output","内部时钟输出",0,0,1),("us","换算时间 µs",100,0,0xFFFFFFFF)], columns=2)
        self.clock_form.pack(fill="x")
        ttk.Button(base, text="设置分频 / 时钟输出", command=lambda: self.guard(self.clock)).pack(anchor="w", pady=5)
        ttk.Button(base, text="时间换算", command=lambda: self.guard(lambda: self.submit("时间换算", [Request("TICKS", (self.clock_form.get()["us"],))]))).pack(anchor="w")
        ttk.Label(base, text="源时钟参数只参与换算，CLKSEL / HSE_CLK 仍需硬件接线。\nSPI / UART 接线请查看 BoardConfig.h 和平台说明。\nCH5xx SDK 桥接通过 UART1 通信，不使用 BLE 无线连接。", justify="left").pack(anchor="w", pady=12)
        self.waves = [WavePanel(tabs, self, ch) for ch in (1, 2)]
        for index, panel in enumerate(self.waves): tabs.add(panel, text=f"CH{index+1} 波形")
        detect = ttk.Frame(tabs, padding=8); tabs.add(detect, text="检测 / 中断")
        self.lead_form = Form(detect, LEAD_FIELDS); self.lead_form.pack(fill="x")
        ttk.Button(detect, text="配置脱落检测", command=lambda: self.guard(lambda: self.submit("脱落检测", [Request("LEAD", tuple(values(LEAD_FIELDS, self.lead_form.get())))]))).pack(anchor="w", pady=5)
        self.lvd_form = Form(detect, [("enabled","低压检测使能",1,0,1),("threshold","阈值码 0..4",4,0,4),("irq","低压中断使能",1,0,1)])
        self.lvd_form.pack(fill="x")
        ttk.Label(detect, text="低压原始码0–4；手册电压映射与本板实测矛盾，物理阈值未校准").pack(anchor="w")
        ttk.Button(detect, text="配置低压检测", command=lambda: self.guard(lambda: self.submit("低压检测", [Request("LVD", tuple(self.lvd_form.get().values()))]))).pack(anchor="w", pady=5)
        self.irq_form = Form(detect, [("channel","波形中断通道",1,1,2),("enabled","波形中断使能",1,0,1),("first","第一地址",1,0,127),("second","第二地址",127,0,127),("count","波形计数阈值",2,0,255)])
        self.irq_form.pack(fill="x")
        ttk.Button(detect, text="配置波形中断", command=lambda: self.guard(lambda: self.submit("波形中断", [Request("WIRQ", tuple(self.irq_form.get().values()))]))).pack(anchor="w", pady=5)
        clear = ttk.Frame(detect); clear.pack(fill="x")
        for label, args in (("清低压",(0,)),("清脱落",(1,)),("CH1 清第一",(2,1,1,0)),("CH1 清第二",(2,1,0,1)),("CH2 清第一",(2,2,1,0)),("CH2 清第二",(2,2,0,1))):
            ttk.Button(clear, text=label, command=lambda a=args: self.submit("清中断", [Request("CLEAR", a)])).pack(side="left", padx=2)
        expert = ttk.Frame(tabs, padding=10); tabs.add(expert, text="寄存器 / 自检")
        self.reg_form = Form(expert, [("bank","Bank 0通用/1波形",0,0,1),("address","寄存器地址（十进制）",2,0,255),("value","写入值（十进制）",0,0,255)])
        self.reg_form.pack(fill="x")
        ttk.Button(expert, text="读寄存器", command=lambda: self.guard(self.read_register)).pack(anchor="w", pady=5)
        self.raw_allowed = tk.BooleanVar(value=False)
        ttk.Checkbutton(expert, text="专家模式：允许原始写入（可能直接使能输出；窗口 2 秒，到期关闭 CHIP_EN）", variable=self.raw_allowed).pack(anchor="w", pady=5)
        ttk.Button(expert, text="原始写入一次", command=lambda: self.guard(self.write_register)).pack(anchor="w")
        ttk.Separator(expert).pack(fill="x", pady=15)
        ttk.Button(expert, text="运行寄存器 / 配置自检（不启动输出，覆盖当前配置）", command=lambda: self.submit("配置自检", self_test_requests())).pack(anchor="w")
        ttk.Label(expert, text="自检覆盖：时钟分频、时间换算、双通道波形上传、非对称、AM、倍率、缩放/偏移、\n放电配置、检测及中断寄存器。结束后关闭芯片。\n通过仅代表通信和可读回配置通过，不代表实测波形、电流或保护触发通过。", justify="left").pack(anchor="w", pady=10)
        row = ttk.Frame(outer); row.pack(fill="x", pady=5)
        for text, fn in (("保存配置", self.save_config),("载入配置", self.load_config),("导出日志", self.export_log)):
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
        self.worker = SerialWorker(self.ports.get().strip(), lambda k, v: self.events.put((k, v)))
        self.worker.start(); self.connection.set("正在连接，等待固件 HELLO…")

    def submit(self, name, requests):
        if not self.worker or not self.worker.is_alive():
            messagebox.showinfo("未连接", "请先连接串口", parent=self.root); return
        self.worker.submit(name, requests)

    def begin(self):
        self.submit("初始化", [Request("BEGIN", tuple(values(BEGIN_FIELDS, self.begin_form.get())))])

    def clock(self):
        config = self.clock_form.get(); self.submit("时钟配置", [Request("CLOCK", (config["divider"], config["output"]))])

    def start(self, channel):
        duration = int(self.duration.get(), 10)
        if not 1 <= duration <= 30000: raise ValueError("单次输出必须为 1..30000 ms")
        self.submit("启动输出", [Request("START", (channel, duration))])

    def stop(self):
        if self.worker: self.worker.stop_output()

    def disconnect(self):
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
            if kind == "connected": self.connection.set(f"已连接 {value} · 初始化后再配置芯片")
            if kind == "disconnected": self.connection.set(str(value)); self.state.set("状态：已断开；故障时以硬件输出检查为准")
            if kind == "progress": self.progress.set(value); continue
            if kind == "rx" and "analog" in value:
                self.state.set(f"CH1运行={value['running1']} CH2运行={value['running2']} | 低压={value['analog'] & 1} 脱落={value['lead'] & 1} | 波形IRQ=0x{value['wave1']:02X} / 0x{value['wave2']:02X} | 已配置={value['applied1']}/{value['applied2']}")
            if kind == "rx" and value.get("event") == "shutdown": self.state.set("输出关闭：" + value.get("reason", "") + "；重新初始化后才能启动")
            if kind == "done": self.progress.set(value + "：完成")
            if kind == "error": self.progress.set("错误：" + str(value))
            # Keep heartbeat traffic out of the visible log; state/status remains logged.
            if kind == "tx" and " HB" in value: continue
            if kind == "rx" and set(value) == {"id", "ok"}: continue
            self.log_line(f"{kind}: {json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value}")
        if not self.closing: self.root.after(50, self.drain)

    def save_config(self):
        config = {"schema": 1, "begin": self.begin_form.get(), "clock": self.clock_form.get(),
                  "lead": self.lead_form.get(), "lvd": self.lvd_form.get(), "irq": self.irq_form.get(),
                  "duration_ms": int(self.duration.get()), "waves": [{"config": panel.get()[0], "samples": panel.get()[1]} for panel in self.waves]}
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if path: Path(path).write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_config(self):
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not path: return
        config = json.loads(Path(path).read_text(encoding="utf-8"))
        if config["schema"] != 1 or len(config["waves"]) != 2: raise ValueError("不支持的配置格式")
        forms = ((self.begin_form,"begin"),(self.clock_form,"clock"),(self.lead_form,"lead"),(self.lvd_form,"lvd"),(self.irq_form,"irq"))
        for form, key in forms: values(form.fields, config[key])
        for wave in config["waves"]: validate_wave(wave["config"], wave["samples"])
        if type(config["duration_ms"]) is not int or not 1 <= config["duration_ms"] <= 30000: raise ValueError("无效输出时长")
        for form, key in forms: form.set(config[key])
        for panel, wave in zip(self.waves, config["waves"]): panel.set(wave["config"], wave["samples"])
        self.duration.set(str(config["duration_ms"]))
        self.raw_allowed.set(False)
        self.log_line("配置已载入界面；尚未发送至芯片")

    def export_log(self):
        path = filedialog.asksaveasfilename(defaultextension=".log")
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
