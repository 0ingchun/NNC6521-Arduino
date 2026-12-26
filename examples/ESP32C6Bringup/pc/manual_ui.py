import json,time
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog
from console_base import Console
from protocol import Request
from manual_model import REGISTERS,RECIPES,CHECKLIST,parse_script,field_value

class ManualConsole(Console):
    def __init__(self,root):
        super().__init__(root)
        self.live_raw=False;self.last_read={};self.field_vars={};self.current_reg=REGISTERS[0];self.last_irq=None;self.last_mode=None
        self.results={name:{'status':'未测','notes':''} for name,_,_ in CHECKLIST}
        base=self.tabs.winfo_children()[0]
        ttk.Separator(base).pack(fill='x',pady=6)
        ttk.Label(base,text='默认接线：CSN21 / INTB18 / RESETN15 / EN10 / MOSI7 / SCLK6 / MISO2。\nBringup 1.6 可在“引脚 / BOOST”页配置，以固件读回为准；ModuleBench 仍为固定接线、外部HV、GPIO22低。').pack(anchor='w')
        self.load_ok=tk.BooleanVar(value=False)
        ttk.Checkbutton(base,text='已接好假负载，允许手动输出（自锁，本次连接有效）',variable=self.load_ok,command=self.output_permission_changed).pack(anchor='w',pady=6)
        self.irq_state=tk.StringVar(value='INTB：连接后读取电平和边沿计数');self.mode_state=tk.StringVar(value='固件状态：未连接')
        ttk.Label(base,textvariable=self.mode_state).pack(anchor='w');ttk.Label(base,textvariable=self.irq_state).pack(anchor='w')
        row=ttk.Frame(base);row.pack(fill='x',pady=6)
        ttk.Button(row,text='清 INTB 边沿计数',command=lambda:self.submit('清INTB计数',[Request('IRQ',(1,))])).pack(side='left')
        ttk.Button(row,text='硬件复位并关闭输出',command=lambda:self.submit('硬件复位',[Request('RESET')])).pack(side='left',padx=8)
        ttk.Button(row,text='读取工厂校准原始值（不应用）',command=lambda:self.guard(self.read_factory_points)).pack(side='left',padx=8)
        self.raw_ms=tk.StringVar(value='30000');self.raw_output=tk.BooleanVar(value=False)
        self.raw_state=tk.StringVar(value='专家会话未开启；先初始化，再开启会话')
        self._register_tab();self._script_tab();self._checklist_tab()
        self.ports.set('COM57' if 'COM57' in self.ports['values'] else self.ports.get())

    def _session_bar(self,parent):
        bar=ttk.Frame(parent);bar.pack(fill='x',pady=5)
        ttk.Label(bar,text='会话时限 ms').pack(side='left');ttk.Entry(bar,textvariable=self.raw_ms,width=8).pack(side='left',padx=4)
        ttk.Checkbutton(bar,text='专家会话允许输出',variable=self.raw_output,command=self.raw_permission_changed).pack(side='left',padx=6)
        ttk.Button(bar,text='开启专家会话',command=lambda:self.guard(self.open_raw)).pack(side='left',padx=4)
        ttk.Button(bar,text='结束会话 / 关闭芯片',command=self.stop).pack(side='left')
        ttk.Label(parent,textvariable=self.raw_state,foreground='#155e75').pack(anchor='w')

    def _register_tab(self):
        tab=ttk.Frame(self.tabs,padding=8);self.tabs.add(tab,text='字段 / PMU / 模拟单元');self._session_bar(tab)
        ttk.Label(tab,text='读取不需要专家会话；写字段需要会话。普通会话禁止 AWG、全局输出及 IDAC 使能。').pack(anchor='w',pady=4)
        area=ttk.Panedwindow(tab,orient='horizontal');area.pack(fill='both',expand=True)
        left=ttk.Frame(area);right=ttk.Frame(area,padding=10);area.add(left,weight=2);area.add(right,weight=3)
        self.regtree=ttk.Treeview(left,columns=('addr','value'),show='tree headings',height=15)
        self.regtree.heading('#0',text='功能 / 寄存器');self.regtree.column('#0',width=270)
        self.regtree.heading('addr',text='Bank:地址');self.regtree.column('addr',width=90)
        self.regtree.heading('value',text='读回');self.regtree.column('value',width=65)
        sb=ttk.Scrollbar(left,command=self.regtree.yview);self.regtree.configure(yscrollcommand=sb.set)
        sb.pack(side='right',fill='y');self.regtree.pack(fill='both',expand=True)
        for i,r in enumerate(REGISTERS):self.regtree.insert('', 'end',iid=str(i),text=r['name'],values=(f"{r['bank']}:0x{r['address']:02X}",'—'))
        self.regtree.bind('<<TreeviewSelect>>',self.select_register)
        self.reg_title=tk.StringVar();ttk.Label(right,textvariable=self.reg_title,font=('Microsoft YaHei',11,'bold')).pack(anchor='w')
        self.reg_note=tk.StringVar();ttk.Label(right,textvariable=self.reg_note,wraplength=560,justify='left',foreground='#8a4a00').pack(anchor='w',pady=6)
        self.reg_fields=ttk.Frame(right);self.reg_fields.pack(fill='x')
        row=ttk.Frame(right);row.pack(fill='x',pady=5)
        ttk.Button(row,text='读取选中寄存器',command=self.read_selected).pack(side='left')
        ttk.Button(row,text='写入字段并读回',command=lambda:self.guard(self.write_fields)).pack(side='left',padx=5)
        ttk.Button(right,text='读取全部兼容寄存器（仅快照）',command=self.snapshot).pack(anchor='w',pady=5)
        self.experimental=tk.BooleanVar(value=False)
        ttk.Checkbutton(right,text='允许操作手册冲突字段（仅实验，不代表芯片支持）',variable=self.experimental).pack(anchor='w')
        ttk.Label(right,text='写1清除位使用脚本或检测页；MASK避免误带入其他清除位。\n原始模式不做电流幅值校验，退出后须重新初始化常规波形。',wraplength=550).pack(anchor='w',pady=8)
        self.regtree.selection_set('0');self.select_register()

    def select_register(self,event=None):
        selected=self.regtree.selection()
        if not selected:return
        self.current_reg=REGISTERS[int(selected[0])];r=self.current_reg
        self.reg_title.set(f"{r['name']}   {'G' if not r['bank'] else 'W'} 0x{r['address']:02X}")
        self.reg_note.set(r['note'] or '按手册字段写入；保留位不由此表单修改。')
        for w in self.reg_fields.winfo_children():w.destroy()
        self.field_vars={};self.field_dirty=False;value=self.last_read.get((r['bank'],r['address']),0)
        if r['bank']==1 and r['address'] in (0x28,0x68):value=(value>>3)&1
        for label,shift,width,maximum in r['fields']:
            row=ttk.Frame(self.reg_fields);row.pack(fill='x',pady=3)
            ttk.Label(row,text=f'[{shift+width-1}:{shift}] {label}').pack(side='left')
            var=tk.StringVar(value=str((value>>shift)&((1<<width)-1)));self.field_vars[label]=var
            var.trace_add('write',lambda *_:setattr(self,'field_dirty',True))
            ttk.Spinbox(row,from_=0,to=maximum,textvariable=var,width=8).pack(side='right')
    def supports_register(self, r):
        return self.lead_low_supported or r['bank'] != 0 or r['address'] not in (0x33, 0x34)

    def snapshot(self):
        self.submit('寄存器快照',[Request('READ',(r['bank'],r['address']))
                              for r in REGISTERS if self.supports_register(r)])

    def read_selected(self):
        if not self.supports_register(self.current_reg):
            self.reg_note.set('读取低阈值需要固件 1.9')
            return
        r=self.current_reg
        if self.submit('读取字段',[Request('READ',(r['bank'],r['address']))]):self.field_dirty=False
    def read_factory_points(self):
        self.require_managed_idle()
        self.submit('工厂校准原始值（仅记录日志，不自动应用）',
                    [Request('CALINFO')] + [Request('OTP',(ch,i)) for ch in (1,2) for i in range(25)])
    def require_raw(self):
        if not self.live_raw:raise ValueError('先初始化，再开启专家会话；会话结束后需重新初始化。')
    def write_fields(self):
        self.require_raw();r=self.current_reg
        if (r['bank'],r['address']) not in self.last_read:raise ValueError('请先读取选中寄存器，确认当前字段值后再修改')
        if r['experimental'] and not self.experimental.get():raise ValueError('该寄存器包含手册冲突字段，请先勾选实验项。')
        mask,v=field_value(r,{k:x.get() for k,x in self.field_vars.items()})
        if self.submit('写字段',[Request('MASK',(r['bank'],r['address'],mask,v)),Request('READ',(r['bank'],r['address']))]):self.field_dirty=False
    def raw_requests(self):
        self.require_managed_idle()
        duration=int(self.raw_ms.get());allow=int(self.raw_output.get())
        if not 100<=duration<=30000:raise ValueError('专家会话100..30000ms')
        if allow and not self.load_ok.get():raise ValueError('先在连接页确认假负载，再允许输出；实测波形需要仪器。')
        return ([Request('ARM',(1,))] if allow else [])+[Request('RAWARM',(duration,allow))]
    def open_raw(self):self.submit('开启专家会话',self.raw_requests())
    def write_register(self):
        self.require_raw()
        if not self.raw_allowed.get():raise ValueError('请勾选专家原始写入选项')
        r=self.reg_form.get();self.submit('原始写入',[Request('WRITE',tuple(r.values())),Request('READ',(r['bank'],r['address']))])
    def start(self,channel):
        if not self.load_ok.get():raise ValueError('当前输出锁定。接好假负载后，在连接页勾选允许手动输出。')
        duration=int(self.duration.get())
        if not 1<=duration<=30000:raise ValueError('输出时长1..30000ms')
        self.check_start_configuration(channel)
        self.submit('手动启动',self.lead_settings.before_start(channel)+[Request('ARM',(1,)),Request('START',(channel,duration))])
    def output_permission_changed(self):
        if not self.load_ok.get():
            self.raw_output.set(False)
            self.stop()
    def raw_permission_changed(self):
        if not self.raw_output.get():self.stop()
    def disconnect(self):
        self.load_ok.set(False);self.live_raw=False;super().disconnect()
    def _script_tab(self):
        tab=ttk.Frame(self.tabs,padding=10);self.tabs.add(tab,text='连续实验脚本')
        ttk.Label(tab,text='一次开启会话，连续执行多条命令，结束自动END。先初始化；无需手动重复RAWARM。').pack(anchor='w')
        row=ttk.Frame(tab);row.pack(fill='x',pady=5)
        self.recipe=ttk.Combobox(row,values=list(RECIPES),state='readonly',width=45);self.recipe.current(0);self.recipe.pack(side='left')
        ttk.Button(row,text='载入模板',command=self.load_recipe).pack(side='left',padx=6)
        ttk.Button(row,text='执行脚本',command=lambda:self.guard(self.run_script)).pack(side='left')
        ttk.Button(row,text='保存脚本',command=lambda:self.guard(self.save_script)).pack(side='left',padx=6)
        ttk.Button(row,text='打开脚本',command=lambda:self.guard(self.open_script)).pack(side='left')
        self.script=tk.Text(tab,height=13,font=('Consolas',11),wrap='none');self.script.pack(fill='both',expand=True);self.load_recipe()
        ttk.Label(tab,text='READ bank addr | WRITE bank addr value | MASK bank addr mask value\nEXPECT bank addr value | WAIT ms | IRQ 0读取/1清计数\n支持十进制和0x十六进制，#注释；最多200条/累计等待20秒。专家会话最长30秒，WAIT仍发送心跳。\n脚本支持观察实验；不会把寄存器读回当作电流、睡眠功耗或中断物理测量。',justify='left').pack(anchor='w',pady=8)
        self._session_bar(tab)
    def load_recipe(self):self.script.delete('1.0','end');self.script.insert('1.0',RECIPES[self.recipe.get()])
    def run_script(self):
        jobs=parse_script(self.script.get('1.0','end'));opening=self.raw_requests()
        wait_ms=sum(r.args[0] for r in jobs if r.command=='WAIT')
        if wait_ms>=int(self.raw_ms.get()):raise ValueError('脚本等待总时长已达到会话期限，请增加会话时限或缩短WAIT')
        self.submit('连续实验',opening+jobs+[Request('END')])
    def save_script(self):
        text=self.script.get('1.0','end');parse_script(text);name=filedialog.asksaveasfilename(initialdir=str(Path(__file__).resolve().parent), defaultextension='.txt')
        if name:Path(name).write_text(text,encoding='utf8')
    def open_script(self):
        name=filedialog.askopenfilename(initialdir=str(Path(__file__).resolve().parent), filetypes=[('脚本','*.txt'),('全部','*.*')])
        if name:
            text=Path(name).read_text(encoding='utf8');parse_script(text);self.script.delete('1.0','end');self.script.insert('1.0',text)

    def _checklist_tab(self):
        tab=ttk.Frame(self.tabs,padding=8);self.tabs.add(tab,text='逐项验收记录')
        self.checktree=ttk.Treeview(tab,columns=('state','entry','needs'),show='tree headings',height=12)
        self.checktree.heading('#0',text='功能');self.checktree.column('#0',width=240)
        for key,title,width in [('state','结果',80),('entry','操作入口',300),('needs','条件/限制',480)]:self.checktree.heading(key,text=title);self.checktree.column(key,width=width)
        sb=ttk.Scrollbar(tab,command=self.checktree.yview);self.checktree.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');self.checktree.pack(fill='both',expand=True)
        for i,(name,entry,needs) in enumerate(CHECKLIST):self.checktree.insert('','end',iid=str(i),text=name,values=('未测',entry,needs))
        self.checktree.bind('<<TreeviewSelect>>',self.select_check)
        row=ttk.Frame(tab);row.pack(fill='x',pady=5)
        self.check_result=ttk.Combobox(row,values=['未测','通过','失败','受限/需硬件','手册冲突'],state='readonly',width=16);self.check_result.set('未测');self.check_result.pack(side='left')
        ttk.Button(row,text='记录所选项',command=lambda:self.guard(self.record_check)).pack(side='left',padx=5)
        ttk.Button(row,text='导出验收JSON',command=lambda:self.guard(self.export_acceptance)).pack(side='left')
        ttk.Button(row,text='载入验收JSON',command=lambda:self.guard(self.import_acceptance)).pack(side='left',padx=5)
        self.check_notes=tk.Text(tab,height=3,wrap='word');self.check_notes.pack(fill='x')
        self.selected_check=None
        self.setup_notes=tk.StringVar(value='用户记录：HV31V；SR1/SR2=1Ω；S0–S1接1kΩ；未接示波器（未自动测量）')
        ttk.Label(tab,text='本次接线/测量条件（请按实际修改）').pack(anchor='w')
        ttk.Entry(tab,textvariable=self.setup_notes).pack(fill='x')
        ttk.Label(tab,text='手动填写仪器读数、负载、HV及SR阻值；命令成功不会替你标记硬件通过。\n级联需要第二模块与时钟接线；本例控制一个芯片，两个窗口可连接不同MCU，但不保证串口同步。').pack(anchor='w',pady=4)
    def select_check(self,event=None):
        self.save_check_draft()
        sel=self.checktree.selection()
        self.selected_check=sel[0] if sel else None
        if sel:
            item=self.results[CHECKLIST[int(sel[0])][0]];self.check_result.set(item['status']);self.check_notes.delete('1.0','end');self.check_notes.insert('1.0',item['notes'])
    def record_check(self):
        sel=self.checktree.selection()
        if not sel:raise ValueError('先选中一个验收项')
        i=int(sel[0]);name,entry,needs=CHECKLIST[i];state=self.check_result.get()
        self.results[name]={'status':state,'notes':self.check_notes.get('1.0','end').strip()};self.checktree.item(sel[0],values=(state,entry,needs))
    def save_check_draft(self):
        if self.selected_check is None:return
        i=int(self.selected_check);name,entry,needs=CHECKLIST[i]
        state=self.check_result.get()
        if state not in self.check_result['values']:raise ValueError('验收状态无效')
        self.results[name]={'status':state,'notes':self.check_notes.get('1.0','end').strip()}
        self.checktree.item(str(i),values=(state,entry,needs))
    def export_acceptance(self):
        self.save_check_draft()
        name=filedialog.asksaveasfilename(initialdir=str(Path(__file__).resolve().parent), defaultextension='.json')
        if name:Path(name).write_text(json.dumps({'schema':1,'time':time.strftime('%Y-%m-%d %H:%M:%S'),'port':self.ports.get(),'setup_notes':self.setup_notes.get(),'results':self.results,'log':list(self.logs)},ensure_ascii=False,indent=2),encoding='utf8')
    def import_acceptance(self):
        name=filedialog.askopenfilename(initialdir=str(Path(__file__).resolve().parent), filetypes=[('JSON','*.json')])
        if not name:return
        data=json.loads(Path(name).read_text(encoding='utf8'))
        if not isinstance(data,dict) or type(data.get('schema')) is not int or data['schema']!=1 or not isinstance(data.get('results'),dict):raise ValueError('验收文件格式不支持')
        pending={}
        for i,(label,entry,needs) in enumerate(CHECKLIST):
            item=data['results'].get(label,{'status':'未测','notes':''})
            if not isinstance(item,dict) or item.get('status') not in self.check_result['values'] or not isinstance(item.get('notes'),str):raise ValueError('验收记录格式错误')
            pending[label]=dict(item)
        notes=data.get('setup_notes','旧记录未填写本次接线，请补充')
        if not isinstance(notes,str):raise ValueError('接线条件格式错误')
        self.selected_check=None;self.results=pending;self.setup_notes.set(notes)
        for i,(label,entry,needs) in enumerate(CHECKLIST):
            self.checktree.item(str(i),values=(pending[label]['status'],entry,needs))
        self.select_check()

    def clear_register_cache(self):
        self.last_read.clear()
        for i in range(len(REGISTERS)):self.regtree.set(str(i),'value','—')

    def on_command(self,request,response):
        super().on_command(request,response)
        if request.command in ('BEGIN','RESET','END','RAWARM') or (request.command=='PINSET' and response.get('changed')):
            self.clear_register_cache();self.live_raw=request.command=='RAWARM'

    def log_line(self,text):
        if text.startswith('disconnected:'):
            self.lead_low_supported=False
            self.clear_register_cache();self.last_mode=None;self.last_irq=None
            self.live_raw=False;self.load_ok.set(False);self.raw_output.set(False)
            self.mode_state.set('固件状态：已断开，重新连接后读取')
            self.raw_state.set('专家会话不可用；重新连接并初始化')
        if text.startswith('rx: '):
            try:r=json.loads(text[4:])
            except ValueError:r={}
            mode_keys=('initialized','raw','armed','en_level','reset_level','spi_hz')
            full_mode=all(k in r for k in mode_keys)
            if 'intb_level' in r:self.irq_state.set(f"INTB电平={r['intb_level']} · 上升沿={r.get('rises','—')} · 下降沿={r.get('falls','—')} · 最近边沿µs={r.get('last_edge_us','—')}")
            if 'raw' in r:
                self.live_raw=bool(r['raw'])
                self.mode_state.set(f"初始化={r.get('initialized','—')} · 专家会话={r['raw']} · 输出解锁={r.get('armed','—')} · EN={r.get('en_level','—')} · SPI配置={r.get('spi_hz','—')}Hz")
                self.raw_state.set('专家会话进行中；每次写入不重开会话，到期/END关闭芯片' if self.live_raw else '专家会话未开启；先初始化，再开启会话')
            if all(k in r for k in ('bank','address','value')):
                key=(r['bank'],r['address']);self.last_read[key]=r['value']
                for i,reg in enumerate(REGISTERS):
                    if (reg['bank'],reg['address'])==key:self.regtree.set(str(i),'value',f"0x{r['value']:02X}")
                if (self.current_reg['bank'],self.current_reg['address'])==key and not self.field_dirty:self.select_register()
            if r.get('event')=='shutdown':self.live_raw=False;self.clear_register_cache()
            if full_mode:
                state=tuple(r[k] for k in mode_keys)
                if state==self.last_mode:return
                self.last_mode=state
            if 'rises' in r:
                state=tuple(r.get(k) for k in ('intb_level','rises','falls','last_edge_us'))
                if state==self.last_irq:return
                self.last_irq=state
        super().log_line(text)
