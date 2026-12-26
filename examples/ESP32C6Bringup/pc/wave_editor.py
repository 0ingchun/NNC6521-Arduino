"""Local waveform draft editor. Applying a draft never sends serial commands."""
import math
import tkinter as tk
from tkinter import ttk, messagebox
from wave_timing import TimingView
from protocol import validate_wave


def sample_limits(config, count):
    """Maximum legal raw sample, including integer shift bins and both phases."""
    validate_wave(config, [0] * count)
    effective_max = min(255, config['maxCurrentMicroamps'] * 1000 // (config['gain'] * 25500))
    result = []
    for index in range(count):
        limit = 255
        for phase in ('positive', 'negative'):
            if not config[phase+'Enabled']: continue
            if config['asymmetric'] and ((phase == 'positive') != (index < 64)): continue
            available = effective_max - config[phase+'Offset']
            limit = min(limit, ((available + 1) << config[phase+'Shift']) - 1)
        result.append(limit)
    return result


def resample(data, count):
    if not 1 <= count <= 128:
        raise ValueError('点数必须为1–128')
    if len(data) == 1:
        return data * count
    if count == 1:
        return data[:1]
    result = []
    for i in range(count):
        position = i * (len(data) - 1) / (count - 1)
        left = int(position)
        right = min(left + 1, len(data) - 1)
        result.append(round(data[left] + (data[right] - data[left]) * (position - left)))
    return result


def draw_segment(data, first, last):
    """Interpolate crossed sample indices so a fast drag does not leave gaps."""
    a, av = first
    b, bv = last
    if a == b:
        data[b] = bv
        return
    for index in range(min(a, b), max(a, b) + 1):
        data[index] = round(av + (bv - av) * (index - a) / (b - a))


class WaveEditor(tk.Toplevel):
    def __init__(self, panel):
        config, data = panel.form.get(), panel.read_samples()
        super().__init__(panel)
        self.panel = panel
        self.config = config
        self.original_data = list(data)
        self.asymmetric = bool(self.config['asymmetric'])
        self.data = (list(data) if len(data)==128 else resample(data,64)*2) if self.asymmetric else resample(data,128)
        self.history = []
        self.drag_last = None
        self.selected = 0
        self.title(f'CH{panel.channel} 自定义波形编辑器')
        self.geometry('1040x680'); self.minsize(850, 580)
        self.transient(panel.winfo_toplevel())
        outer = ttk.Frame(self, padding=12); outer.pack(fill='both', expand=True)
        ttk.Label(outer, text='按住鼠标左键绘制曲线；拖过的点自动连线。也可选中样点后输入准确码值。').pack(anchor='w')
        note = ('非对称模式：正、负半周各64点，分别编辑；码值均为非负数。' if self.asymmetric else
                '普通模式：同一组样点用于已启用的半周；AM模式下编辑的是包络。')
        ttk.Label(outer, text=note).pack(anchor='w', pady=(3, 8))
        row = ttk.Frame(outer); row.pack(fill='x')
        ttk.Label(row, text='编辑范围').pack(side='left')
        self.phase = ttk.Combobox(row, state='readonly', width=18,
                                 values=['正半周（前64点）', '负半周（后64点）'] if self.asymmetric else ['整组样点'])
        self.phase.current(0); self.phase.pack(side='left', padx=6)
        self.phase.bind('<<ComboboxSelected>>', self.change_phase)
        ttk.Label(row, text='点数').pack(side='left')
        self.count = tk.StringVar(value=str(64 if self.asymmetric else len(self.data)))
        ttk.Spinbox(row, from_=1, to=128, width=6, textvariable=self.count,
                    state='disabled' if self.asymmetric else 'normal').pack(side='left', padx=6)
        ttk.Button(row, text='重采样', command=lambda: self.guard(self.resize_data),
                   state='disabled' if self.asymmetric else 'normal').pack(side='left')
        ttk.Label(row, text='目标峰值码').pack(side='left', padx=(18, 0))
        self.peak = tk.StringVar(value=str(max(self.current())))
        self.peak_box = ttk.Spinbox(row, from_=0, to=255, width=6, textvariable=self.peak)
        self.peak_box.pack(side='left', padx=6)
        ttk.Button(row, text='缩放本段', command=lambda: self.guard(self.scale_data)).pack(side='left')
        row = ttk.Frame(outer); row.pack(fill='x', pady=8)
        ttk.Label(row, text='快速形状').pack(side='left')
        self.shape = ttk.Combobox(row, state='readonly', width=12,
                                 values=['半正弦', '三角', '矩形脉冲', '上升斜坡', '下降斜坡', '恒定值'])
        self.shape.current(0); self.shape.pack(side='left', padx=6)
        ttk.Label(row, text='脉冲占空比 %').pack(side='left')
        self.duty = tk.StringVar(value='50')
        ttk.Spinbox(row, from_=0, to=100, width=6, textvariable=self.duty).pack(side='left', padx=6)
        ttk.Button(row, text='生成本段', command=lambda: self.guard(self.generate)).pack(side='left')
        ttk.Button(row, text='本段清零', command=lambda: self.replace([0] * len(self.current()))).pack(side='left', padx=6)
        self.undo_button = ttk.Button(row, text='撤销', command=self.undo); self.undo_button.pack(side='left')
        if self.asymmetric:
            ttk.Button(row, text='本段复制到另一半周', command=self.copy_phase).pack(side='left', padx=6)
        self.canvas = tk.Canvas(outer, background='#101f30', highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda e: self.render(update_controls=False))
        self.canvas.bind('<Button-1>', self.begin_draw)
        self.canvas.bind('<B1-Motion>', self.drag_draw)
        self.canvas.bind('<ButtonRelease-1>', lambda e: self.end_draw())
        row = ttk.Frame(outer); row.pack(fill='x', pady=8)
        ttk.Label(row, text='本段样点索引（从0开始）').pack(side='left')
        self.index = tk.StringVar(value='0'); self.value = tk.StringVar(value=str(self.current()[0]))
        self.index_box = ttk.Spinbox(row, from_=0, to=len(self.current())-1, width=6, textvariable=self.index)
        self.index_box.pack(side='left', padx=6)
        ttk.Button(row, text='选中 / 读取', command=lambda: self.guard(self.select_sample)).pack(side='left')
        ttk.Label(row, text='码值 0–255').pack(side='left', padx=(18, 0))
        self.value_box = ttk.Spinbox(row, from_=0, to=255, width=6, textvariable=self.value)
        self.value_box.pack(side='left', padx=6)
        ttk.Button(row, text='设置该点', command=lambda: self.guard(self.set_sample)).pack(side='left')
        self.status = tk.StringVar()
        ttk.Label(outer, textvariable=self.status, wraplength=980).pack(anchor='w')
        self.timing = TimingView(outer, panel, lambda: len(self.data), title='草稿时间参数（当前点数 + 主窗口时序 / 时钟，非实测）')
        self.timing.pack(fill='x', pady=4)
        ttk.Label(outer, text='图中纵轴为原始码值，不是电压或实测电流。应用时沿用主窗口的倍率、时序和标称电流上限。').pack(anchor='w', pady=5)
        row = ttk.Frame(outer); row.pack(fill='x', pady=(4, 0))
        ttk.Button(row, text='取消', command=self.destroy).pack(side='right')
        self.apply_button = ttk.Button(row, text='应用到采样数组（不发送）', command=lambda: self.guard(self.apply))
        self.apply_button.pack(side='right', padx=8)
        self.refresh_pending = None
        self.limit_notice = ''
        self.traces = [(var, var.trace_add('write', self.schedule_limits)) for var in panel.form.variables.values()]
        self.bind('<Destroy>', self.cleanup_limits, add='+')
        self.render()

    def schedule_limits(self, *args):
        if self.refresh_pending is None:
            self.refresh_pending = self.after_idle(self.refresh_limits)

    def refresh_limits(self):
        self.refresh_pending = None
        self.drag_last = None
        self.render()

    def cleanup_limits(self, event):
        if event.widget is not self: return
        if self.refresh_pending is not None: self.after_cancel(self.refresh_pending)
        for var, token in self.traces: var.trace_remove('write', token)

    def limits(self):
        config = self.panel.form.get()
        if bool(config['asymmetric']) != self.asymmetric:
            raise ValueError('主窗口模式已改变，请重新打开编辑器')
        return sample_limits(config, len(self.data))

    def current_limit(self):
        start, _ = self.bounds()
        return self.limits()[start]

    def guard(self, action):
        try:
            action()
        except (ValueError, TypeError) as exc:
            messagebox.showerror('波形参数', str(exc), parent=self)

    @staticmethod
    def integer(text, low, high, label):
        try: value = int(text)
        except ValueError: raise ValueError(f'{label}必须是整数') from None
        if not low <= value <= high: raise ValueError(f'{label}范围为{low}–{high}')
        return value

    def bounds(self):
        start = 64 if self.asymmetric and self.phase.current() == 1 else 0
        return start, start + 64 if self.asymmetric else len(self.data)

    def current(self):
        start, end = self.bounds()
        return self.data[start:end]

    def remember(self):
        self.history.append(list(self.data)); self.history = self.history[-50:]

    def replace(self, data):
        self.current_limit()
        self.remember()
        start, end = self.bounds(); self.data[start:end] = data
        self.selected = min(self.selected, len(data)-1); self.render()

    def resize_data(self):
        self.replace(resample(self.current(), self.integer(self.count.get(), 1, 128, '点数')))

    def scale_data(self):
        peak = min(self.integer(self.peak.get(), 0, 255, '峰值码'), self.current_limit())
        self.peak.set(str(peak))
        data = self.current(); old = max(data)
        if not old: raise ValueError('全零曲线无法缩放，请先绘制或生成形状。')
        self.replace([round(v * peak / old) for v in data])

    def generate(self):
        peak = min(self.integer(self.peak.get(), 0, 255, '峰值码'), self.current_limit())
        self.peak.set(str(peak))
        duty = self.integer(self.duty.get(), 0, 100, '占空比') if self.shape.get()=='矩形脉冲' else 50
        count = len(self.current())
        if self.shape.get() in ('半正弦','三角') and count<3:raise ValueError('半正弦和三角至少需要3个点')
        data = []
        for i in range(count):
            x = i / max(1, count-1)
            fraction = {'半正弦': math.sin(math.pi*x), '三角': 1-abs(2*x-1),
                        '上升斜坡': x, '下降斜坡': 1-x, '恒定值': 1,
                        '矩形脉冲': int(i < round(count*duty/100))}[self.shape.get()]
            data.append(fraction)
        maximum=max(data)
        self.replace([round(peak*v/maximum) if maximum else 0 for v in data])

    def copy_phase(self):
        self.remember(); current = self.current(); start, _ = self.bounds()
        other = 0 if start else 64; self.data[other:other+64] = current; self.render()

    def undo(self):
        if self.history:
            self.data = self.history.pop(); self.selected = min(self.selected, len(self.current())-1)
            self.render()

    def change_phase(self, event=None):
        self.selected = 0; self.drag_last = None; self.peak.set(str(max(self.current()))); self.render()

    def select_sample(self):
        self.selected = self.integer(self.index.get(), 0, len(self.current())-1, '样点索引'); self.render()

    def set_sample(self):
        index = self.integer(self.index.get(), 0, len(self.current())-1, '样点索引')
        value = self.integer(self.value.get(), 0, 255, '码值')
        data = self.current(); data[index] = value; self.selected = index; self.replace(data)

    def plot_bounds(self):
        return 48, 24, max(100, self.canvas.winfo_width()-22), max(80, self.canvas.winfo_height()-34)

    def sample_at(self, event):
        left, top, right, bottom = self.plot_bounds()
        x = max(0, min(1, (event.x-left)/(right-left)))
        y = max(0, min(1, (bottom-event.y)/(bottom-top)))
        return round(x*(len(self.current())-1)), min(round(y*255), self.current_limit())

    def begin_draw(self, event):
        try: point = self.sample_at(event)
        except ValueError:
            self.drag_last = None; self.render(); return
        self.remember(); self.drag_last = point; self.drag_draw(event)

    def drag_draw(self, event):
        if self.drag_last is None: return
        try: point = self.sample_at(event)
        except ValueError:
            self.drag_last = None; self.render(); return
        data = self.current()
        draw_segment(data, self.drag_last, point)
        start, end = self.bounds(); self.data[start:end] = data
        self.selected = point[0]; self.drag_last = point; self.render()

    def end_draw(self):
        self.drag_last = None

    def render(self, update_controls=True):
        if not hasattr(self, 'status'): return
        try:
            limits = self.limits()
            clipped = [min(v, cap) for v, cap in zip(self.data, limits)]
            if clipped != self.data: self.limit_notice = '超出部分已限制到当前上限；仅修改草稿'
            self.data = clipped
            cap = limits[self.bounds()[0]]
            self.apply_button.configure(state='normal')
        except ValueError as exc:
            self.canvas.delete('all')
            self.canvas.create_text(20, 30, anchor='nw', text='当前不能绘制：'+str(exc), fill='#ffbd69', width=760)
            self.status.set('请先修改主窗口参数；未更改采样数组或发送命令')
            self.apply_button.configure(state='disabled')
            return
        self.peak_box.configure(to=cap); self.value_box.configure(to=cap)
        data = self.current(); left, top, right, bottom = self.plot_bounds()
        self.canvas.delete('all')
        limit_y = bottom-cap/255*(bottom-top)
        if cap < 255:
            self.canvas.create_rectangle(left, top, right, limit_y, fill='#49313b', outline='')
        for value in (0, 64, 128, 192, 255):
            y = bottom-value/255*(bottom-top)
            self.canvas.create_line(left, y, right, y, fill='#2d4258')
            self.canvas.create_text(left-8, y, text=str(value), anchor='e', fill='#c7d9eb')
        self.canvas.create_line(left, limit_y, right, limit_y, fill='#ff798c', dash=(5,3), width=2)
        self.canvas.create_text(right, limit_y+3, text=f'可绘制上限 {cap}', anchor='ne', fill='#ffbd69')
        color = '#ffc36d' if self.asymmetric and self.phase.current() else '#4fe1b0'
        points = [(left+i/max(1, len(data)-1)*(right-left), bottom-v/255*(bottom-top)) for i,v in enumerate(data)]
        line = [v for point in points for v in point]
        if len(data) == 1: line += [right, points[0][1]]
        self.canvas.create_line(*line, fill=color, width=2)
        for i,(x,y) in enumerate(points):
            r = 5 if i == self.selected else 2
            self.canvas.create_oval(x-r,y-r,x+r,y+r,fill=color,outline='white' if i==self.selected else color)
        self.canvas.create_text(left,bottom+18,anchor='w',text='0',fill='#c7d9eb')
        self.canvas.create_text(right,bottom+18,anchor='e',text=str(len(data)-1),fill='#c7d9eb')
        if update_controls:
            self.count.set(str(len(data))); self.index.set(str(self.selected)); self.value.set(str(data[self.selected]))
        self.index_box.configure(to=len(data)-1)
        self.undo_button.configure(state='normal' if self.history else 'disabled')
        self.status.set(f'可绘制码值 0–{cap}（按倍率、右移、偏移及电流上限） · 当前段 {len(data)} 点 · 峰值码 {max(data)} · 选中 [{self.selected}] = {data[self.selected]} · {self.limit_notice or "草稿尚未应用"}')
        self.timing.schedule()

    def apply(self):
        config = self.panel.form.get()
        if bool(config['asymmetric']) != self.asymmetric:
            raise ValueError('主窗口的非对称模式已改变，请关闭编辑器后重新打开。')
        if self.panel.read_samples()!=self.original_data:
            raise ValueError('主窗口数组已改变，不能用旧草稿覆盖；请关闭编辑器后重新打开。')
        self.data = [min(v, cap) for v, cap in zip(self.data, self.limits())]
        # WavePanel.set validates every sample and the configured nominal current limit.
        self.panel.set(config, list(self.data))
        self.destroy()
