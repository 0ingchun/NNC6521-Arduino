"""Discrete sample/time preview and explicitly assumed AM carrier illustration."""
import bisect
import math
import tkinter as tk
from tkinter import ttk

from protocol import validate_wave
from wave_timing import calculate_timing, format_time
from current_pipeline import RAW,target_ua,SOURCES,response_description

AM_ASSUMPTION = 'AM名义示意：交变周期作完整周期，正负各半周期，每半周期末插入一次交变间隔；样点间载波相位连续，起始为正。实际时序待实测。'


def preview_records(config, data, source, divider, coefficient_na=25500):
    validate_wave(config,data,coefficient_na)
    timing=calculate_timing(config,len(data),source,divider)
    result=[]
    for phase,sign,start in (('positive',1,0),('negative',-1,timing['positive_us']+timing['rest_us'])):
        if not config[phase+'Enabled']:continue
        offset=64 if config['asymmetric'] and phase=='negative' else 0
        part=data[offset:offset+64] if config['asymmetric'] else data
        interval=timing[phase+'_interval_us']
        for i,code in enumerate(part):
            effective=(code>>config[phase+'Shift'])+config[phase+'Offset']
            result.append(dict(phase=phase,index=i,address=offset+i,code=code,effective=effective,
                               current_ua=sign*effective*config['gain']*coefficient_na/1000,
                               start_us=start+i*interval,end_us=start+(i+1)*interval))
    return result,timing


def carrier_segments(records, start, end, period, gap, limit=2000):
    """Assumed equal-polarity carrier, with gap INSIDE each half-period.

    Pure display math. No claim that hardware inserts gaps this way. Bound work
    before allocating events, and include sample boundaries exactly.
    """
    if period<=0 or gap<0 or gap>=period/2:
        raise ValueError('按当前示意假设，交变间隔须小于半个交变周期；仍可查看包络样点。')
    active_start=max(start,records[0]['start_us']) if records else end
    active_end=min(end,records[-1]['end_us']) if records else start
    if active_start>=active_end:return [(start,end,0)]
    half=period/2
    lo,hi=math.floor(active_start/half),math.ceil(active_end/half)
    if (hi-lo+1)*2+len(records)*2>limit:
        raise ValueError('载波过密：请放大，或用“逐点表”选中一个样点展开；此处未抽点绘制载波。')
    events={start,end}
    for k in range(lo,hi+1):
        for t in (k*half,(k+1)*half-gap):
                if active_start<t<active_end:events.add(t)
    for record in records:
        for t in (record['start_us'],record['end_us']):
            if start<t<end:events.add(t)
    events=sorted(events);starts=[r['start_us'] for r in records];segments=[]
    for a,b in zip(events,events[1:]):
        mid=(a+b)/2;i=bisect.bisect_right(starts,mid)-1;current=0
        if i>=0 and mid<records[i]['end_us']:
            k=math.floor(mid/half)
            if mid<(k+1)*half-gap:current=abs(records[i]['current_ua'])*(1 if k%2==0 else -1)
        segments.append((a,b,current))
    return segments


class WavePreview(ttk.Frame):
    def __init__(self,parent,panel,expanded=False):
        super().__init__(parent)
        self.expanded=expanded;self.large_window=None
        self.panel=panel;self.records=[];self.model=None;self.points=[];self.pending=None;self.table=None
        row=ttk.Frame(self);row.pack(fill='x')
        ttk.Label(row,text='预览范围').pack(side='left')
        self.scope=tk.StringVar(value='有效波形')
        box=ttk.Combobox(row,textvariable=self.scope,values=('有效波形','完整周期','选中样点'),state='readonly',width=10)
        box.pack(side='left',padx=4);box.bind('<<ComboboxSelected>>',lambda e:self.reset_view())
        ttk.Label(row,text='横向缩放').pack(side='left')
        self.zoom=tk.StringVar(value='1')
        box=ttk.Combobox(row,textvariable=self.zoom,values=('1','2','4','8','16','32','64'),state='readonly',width=4)
        box.pack(side='left',padx=4);box.bind('<<ComboboxSelected>>',lambda e:self.draw())
        self.carrier=tk.BooleanVar(value=True)
        ttk.Checkbutton(row,text='AM载波（名义）',variable=self.carrier,command=self.draw).pack(side='left',padx=6)
        ttk.Button(row,text='逐点表 / 定位',command=self.open_table).pack(side='left')
        if not expanded:ttk.Button(row,text='大图',command=self.open_large).pack(side='left',padx=4)
        self.selected=tk.IntVar(value=0)
        self.canvas=tk.Canvas(self,height=350 if expanded else 90,background='#101f30',highlightthickness=0)
        self.canvas.pack(fill='both',expand=True,pady=(3,0))
        self.scroll=ttk.Scrollbar(self,orient='horizontal',command=self.scroll_x)
        self.scroll.pack(fill='x');self.canvas.configure(xscrollcommand=self.scroll.set)
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.canvas.bind('<Motion>',self.hover);self.canvas.bind('<Button-1>',self.pick)
        self.detail=tk.StringVar(value='圆点为样点起始；阶梯为保持值。鼠标指向样点查看数值，横轴为时间。')
        ttk.Label(self,textvariable=self.detail).pack(anchor='w')
        self.notice=tk.StringVar()
        label=ttk.Label(self,textvariable=self.notice,foreground='#155e75',wraplength=1100)
        label.pack(fill='x');self.bind('<Configure>',lambda e:label.configure(wraplength=max(300,e.width-10)))
        watched=[*panel.form.variables.values(),panel.app.begin_form.variables['sourceHz'],panel.app.clock_form.variables['divider']]
        self.traces=[(v,v.trace_add('write',self.schedule)) for v in watched]
        self.bind('<Destroy>',self.cleanup,add='+')
        self.schedule()

    def cleanup(self,event):
        if event.widget is not self:return
        if self.pending is not None:self.after_cancel(self.pending)
        for var,token in self.traces:var.trace_remove('write',token)

    def schedule(self,*_):
        if self.pending is None:self.pending=self.after_idle(self.refresh)

    def refresh(self):
        self.pending=None
        try:
            c,data=self.panel.get();source=int(self.panel.app.begin_form.variables['sourceHz'].get());divider=int(self.panel.app.clock_form.variables['divider'].get())
            model=self.panel.confirmed_current_model(c,data) if hasattr(self.panel,'confirmed_current_model') else None
            self.current_label='标称'
            coefficient=25500
            if model:
                coefficient=model['coefficient_na'];self.current_label=SOURCES.get(model.get('source',1),'系数')+'模型'
            elif hasattr(self.panel,'current_mode') and self.panel.current_mode.get()!=RAW:
                peak=target_ua(self.panel.target_current.get())
                if peak>c['maxCurrentMicroamps']:raise ValueError('目标峰值超过电流上限')
                if not max(data):raise ValueError('全零形状不能配置非零电流')
                coefficient=peak*1000/(max(data)*c['gain']);self.current_label='目标（待固件换算）'
            if hasattr(self.panel,'current_notice'):
                self.panel.current_notice.set(response_description(model) if model else
                    ('原始码按25.5µA/码标称换算；预览非实测。' if self.current_label=='标称' else '参数尚未按当前目标确认上传；以下为目标预览，等待固件换算。'))
            records,timing=preview_records(c,data,source,divider,coefficient)
            self.records=records;self.model=(c,data,timing)
            self.selected.set(min(self.selected.get(),len(records)-1));self.draw();self.fill_table()
            self.detail.set(self.describe(self.selected.get()))
        except (ValueError,TypeError,KeyError) as exc:
            self.model=None;self.records=[];self.points=[];self.canvas.delete('all');self.fill_table()
            self.notice.set(f'预览暂不可用：{exc}');self.detail.set('请修正输入后查看；旧预览已清除。')
            self.panel.summary.set('参数无效，旧预览和逐点数值已清除。')
        if self.large_window is not None and self.large_window.winfo_exists():self.large_plot.schedule()

    def reset_view(self):
        self.canvas.xview_moveto(0);self.draw()

    def scroll_x(self,*args):
        self.canvas.xview(*args);self.draw()

    def domain(self):
        timing=self.model[2]
        if self.scope.get()=='选中样点':
            r=self.records[self.selected.get()];return r['start_us'],r['end_us']
        return 0,timing['period_us'] if self.scope.get()=='完整周期' else max(r['end_us'] for r in self.records)

    def draw(self):
        if not self.model or not self.winfo_exists():return
        c,data,timing=self.model;canvas=self.canvas
        width=max(400,canvas.winfo_width());height=max(75,canvas.winfo_height())
        world=width*int(self.zoom.get());canvas.configure(scrollregion=(0,0,world,height))
        left=canvas.canvasx(0);right=left+width
        start,end=self.domain();span=end-start
        def x(t):return 45+(t-start)/span*(world-70)
        def time_at(px):return start+(px-45)/(world-70)*span
        visible_start=max(start,time_at(left));visible_end=min(end,time_at(right))
        peak=max(abs(r['current_ua']) for r in self.records);yscale=max(1,peak*1.12)
        mid=height/2;amplitude=max(10,height/2-24)
        def y(value):return mid-value/yscale*amplitude
        canvas.delete('all');self.points=[]
        canvas.create_line(left,mid,right,mid,fill='#667788')
        for i in range(5):
            px=left+45+(width-70)*i/4;t=time_at(px)
            if start<=t<=end:
                canvas.create_line(px,25,px,height-22,fill='#23364b')
                canvas.create_text(px,height-10,text=format_time(t),fill='#c7d9eb')
        show_carrier=bool(c['alternating'] and self.carrier.get())
        if self.scope.get()=='选中样点':
            header='选中样点内展开（横轴为周期内相对时间）'
        else:header='有效波形（不含末尾静默）' if self.scope.get()=='有效波形' else '完整周期（含死区 / 静默）'
        canvas.create_text(left+8,10,text=header+' · 非实测',anchor='w',fill='#c7d9eb')
        for index,r in enumerate(self.records):
            if r['end_us']<=visible_start or r['start_us']>=visible_end:continue
            color='#4fe1b0' if r['phase']=='positive' else '#ffc36d'
            a,b=max(r['start_us'],visible_start),min(r['end_us'],visible_end)
            yy=y(r['current_ua']);dash=(4,3) if show_carrier else ()
            canvas.create_line(x(a),yy,x(b),yy,fill=color,width=2,dash=dash,tags='sample_hold')
            if not show_carrier:
                previous=self.records[index-1] if index else None
                before=previous['current_ua'] if previous and previous['end_us']==r['start_us'] else 0
                if visible_start<=r['start_us']<=visible_end:canvas.create_line(x(r['start_us']),y(before),x(r['start_us']),yy,fill=color)
                following=self.records[index+1] if index+1<len(self.records) else None
                if not following or following['start_us']!=r['end_us']:
                    if visible_start<=r['end_us']<=visible_end:canvas.create_line(x(r['end_us']),yy,x(r['end_us']),mid,fill=color)
            if show_carrier:canvas.create_line(x(a),y(-r['current_ua']),x(b),y(-r['current_ua']),fill='#ffc36d',dash=(4,3))
            if visible_start<=r['start_us']<=visible_end:
                px=x(r['start_us']);radius=4 if index==self.selected.get() else 3
                canvas.create_oval(px-radius,yy-radius,px+radius,yy+radius,fill=color,outline='white',tags='sample_dot')
                self.points.append((px,yy,index))
                if x(r['end_us'])-px>=34:canvas.create_text(px+4,yy-11 if r['current_ua']>=0 else yy+11,text=str(r['address']),anchor='w',fill=color)
        warning=''
        if show_carrier and visible_end>visible_start:
            try:
                segments=carrier_segments(self.records,visible_start,visible_end,timing['alternating_us'],timing['alternating_silent_us'])
                coords=[]
                for a,b,value in segments:coords.extend((x(a),y(value),x(b),y(value)))
                if len(coords)>=4:canvas.create_line(*coords,fill='#86bbff',width=1,tags='carrier')
                canvas.tag_raise('sample_dot')
            except ValueError as exc:warning=str(exc)
        am_note=AM_ASSUMPTION if self.expanded else 'AM名义示意，绘图假设见“大图”；实际载波时序待实测。'
        self.notice.set((am_note if c['alternating'] else '圆点=样点起始；阶梯=保持值；正负按时间顺序绘制，死区/静默为0。')+(' '+warning if warning else ''))
        self.panel.summary.set(f'{len(data)} 个存储样点 · {len(self.records)} 个启用半周样点 · {self.current_label}峰值 {peak:g} µA · 非实测')

    def describe(self,index):
        r=self.records[index];name='包络' if self.model[0]['alternating'] else '正半周' if r['phase']=='positive' else '负半周'
        return (f'{name} 点{r["index"]} / 数组[{r["address"]}]：原码 {r["code"]} → 有效码 {r["effective"]}；'
                f'{self.current_label} {r["current_ua"]:g} µA；{format_time(r["start_us"])}–{format_time(r["end_us"])}，保持 {format_time(r["end_us"]-r["start_us"])}')

    def closest(self,event):
        if not self.points:return None
        px=self.canvas.canvasx(event.x)
        point=min(self.points,key=lambda p:(p[0]-px)**2+(p[1]-event.y)**2)
        return point[2] if (point[0]-px)**2+(point[1]-event.y)**2<=400 else None

    def hover(self,event):
        index=self.closest(event)
        if index is not None:self.detail.set(self.describe(index))

    def pick(self,event):
        index=self.closest(event)
        if index is not None:self.selected.set(index);self.detail.set(self.describe(index));self.draw()

    def open_table(self):
        if self.table is not None and self.table.winfo_exists():self.table.lift();return
        self.table=tk.Toplevel(self);self.table.title('逐点数值 · 双击定位并展开该点');self.table.geometry('960x550')
        columns=('phase','address','code','effective','current','start','hold')
        self.tree=ttk.Treeview(self.table,columns=columns,show='headings',selectmode='browse')
        for key,label in zip(columns,('半周 / 包络','数组索引','原码','有效码','预览 µA（非实测）','起始 µs','保持 µs')):
            self.tree.heading(key,text=label);self.tree.column(key,width=125,anchor='center')
        bar=ttk.Scrollbar(self.table,command=self.tree.yview);self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side='right',fill='y');self.tree.pack(fill='both',expand=True)
        ttk.Button(self.table,text='定位并展开选中样点',command=self.locate).pack(pady=6)
        self.tree.bind('<Double-1>',lambda e:self.locate());self.fill_table()

    def open_large(self):
        if self.large_window is not None and self.large_window.winfo_exists():self.large_window.lift();return
        self.large_window=tk.Toplevel(self);self.large_window.title('波形大图 · 离散样点 / AM名义载波')
        self.large_window.geometry('1150x650');self.large_window.minsize(800,450)
        plot=WavePreview(self.large_window,self.panel,expanded=True);plot.pack(fill='both',expand=True,padx=10,pady=10)
        plot.scope.set(self.scope.get());plot.carrier.set(self.carrier.get());plot.selected.set(self.selected.get())
        self.large_plot=plot

    def fill_table(self):
        if self.table is None or not self.table.winfo_exists():return
        self.tree.delete(*self.tree.get_children())
        for i,r in enumerate(self.records):
            label='包络' if self.model[0]['alternating'] else '正' if r['phase']=='positive' else '负'
            self.tree.insert('', 'end',iid=str(i),values=(label,r['address'],r['code'],r['effective'],f'{r["current_ua"]:g}',f'{r["start_us"]:.9g}',f'{r["end_us"]-r["start_us"]:.9g}'))

    def locate(self):
        selected=self.tree.selection()
        if not selected or not self.model:return
        index=int(selected[0]);self.selected.set(index);self.scope.set('选中样点');self.zoom.set('1')
        self.detail.set(self.describe(index));self.reset_view();self.winfo_toplevel().lift()
