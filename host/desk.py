"""Desktop monitor for BlackBoxAuto. No serial writes or automatic connection."""
from pathlib import Path
import webbrowser, time, tkinter as tk, csv, contextlib, io
from collections import deque
from metrics import APP, status, timing, static, read_log
import monitor
import verify_replay
REC=APP/'records'
OFFLINE=APP/'data'/'20261227_145628_723242_watch300.txt'
INK='#2b2b2b'; BG='#f4f4f4'; TEAL='#545454'; MUTED='#5d5d5d'; AMBER='#676767'
FONT='Microsoft YaHei UI'
SAMPLE=30
class Window:
    def __init__(self):
        self.clear()
    def clear(self):
        self.last=None
        self.chart=deque(maxlen=150)
        self.ready=deque(maxlen=SAMPLE)
        self.errors=0
        self.reason=''
        self.perf=''
    def add(self,t,s):
        if s.startswith('PERF,'):
            n,lo,hi,total,late,read=timing(s)
            self.perf=f'TIM3  ·  {n} 个间隔   均值 {total/n:.1f} µs   范围 {lo}–{hi} µs   最迟 {late} µs   最长读取 {read} µs'
        elif s.startswith('FAULT,'):
            self.reason=s[6:]; self.ready.clear()
        elif s.startswith('ERR,'):
            self.errors+=1; self.ready.clear(); self.last=None; self.perf=''
            if s!='ERR,IMU_READ': self.reason=''
        elif s.startswith('S,'):
            p=status(t,s)
            if (not self.last or p.state!='READY' or self.last.state!='READY'
                or not 0<t-self.last.t<=.85 or self.last[2]!=p.count or self.last[5:]!=p[5:]):
                self.ready.clear()
            if p.state=='READY': self.ready.append(p)
            if p.state in ('READY','ARMED','LEVEL','CAPTURE'): self.chart.append(p)
            self.last=p
        elif s.startswith(('BEGIN,','SAVE,','ARM,','TILT,')):
            self.ready.clear();self.last=None;self.perf=''
    def snapshot(self):
        if len(self.ready)<SAMPLE: raise ValueError(f'请保持静止，等待 {SAMPLE} 条连续 READY')
        d=static(self.ready)
        if not 13.5<=d['span_s']<=16 or d['roll']['span']>1.0 or d['acc']['span']>3.0:
            raise ValueError('时间或波动超出本次静置筛选条件，等小板稳定后再试')
        return d

class Desk:
    def __init__(self,root):
        self.r=root
        self.r.title('STM32  |  黑匣子实测台')
        self.r.geometry('968x692')
        self.r.minsize(818,626)
        self.r.configure(bg=BG)
        self.model=Window()
        self.port=None; self.log=None; self.pending=bytearray()
        self.last_rx=None; self.last_save=None; self.offline=False
        self.playback=monitor.Reader(REC)
        self.alerts=0
        def row(bg=BG,pad=18,dy=0):
            w=tk.Frame(root,bg=bg)
            w.pack(fill='x',padx=pad,pady=dy)
            return w
        def label(parent,text='',size=10,fg=INK,bold=False,side='left',pad=6):
            w=tk.Label(parent,text=text,anchor='w',bg=parent['bg'],fg=fg,
                font=(FONT,size,'bold' if bold else 'normal'))
            w.pack(side=side,padx=pad,pady=4)
            return w
        def button(parent,title,action,accent=False):
            b=tk.Button(parent,text=title,bg=TEAL if accent else '#ececec',
                 fg='white' if accent else INK,command=action,borderwidth=0,padx=12,pady=7,
                 activebackground='#dcdcdc',cursor='hand2',font=(FONT,10,'bold'))
            b.pack(side='left',padx=4,pady=6)
            return b
        top=row(INK,0)
        label(top,'STM32    /    黑匣子实测台',15,'white',True,pad=22)
        self.mode=label(top,'',10,'#d4d4d4',True,'right',20)
        controls=row(dy=4)
        self.connect=button(controls,'连接 CH340',self.toggle,True)
        self.history=button(controls,'静置记录',self.show_history)
        button(controls,'事件回放',lambda:webbrowser.open((APP/'demo/Relecture_STM32.html').as_uri()))
        button(controls,'数据文件夹',lambda:webbrowser.open(REC.as_uri()))
        self.who=label(controls,'',10,MUTED,side='right')
        cards=row('white')
        self.cards=[]
        for title,color in [('融合横滚角',TEAL),('加速度计角度',AMBER),('两路读数差',INK),('存档条数',INK)]:
            box=tk.Frame(cards,bg='white'); box.pack(side='left',fill='x',expand=True,padx=12,pady=5)
            tk.Label(box,bg='white',fg=MUTED,text=title,font=(FONT,10),anchor='w').pack(fill='x')
            w=tk.Label(box,bg='white',fg=color,font=(FONT,18,'bold'),width=10,anchor='w')
            w.pack(fill='x');self.cards.append(w)
        caption=row()
        self.graphname=label(caption,'',10,INK,True)
        label(caption,'━  加速度计角度',10,AMBER,side='right')
        label(caption,'━  融合横滚角',10,TEAL,side='right')
        self.plot=tk.Canvas(root,bg='white',height=228,highlightthickness=0)
        self.plot.pack(fill='both',expand=True,padx=18)
        self.plot.bind('<Configure>',lambda _:self.draw())
        self.stats=label(row('white'),'',10,INK,pad=14)
        self.timer=label(row(),'',10,MUTED)
        self.feedback=label(row(),'',10,TEAL,True)
        bottom=row('white')
        label(bottom,'独立参考角 °',10,INK,True,pad=12)
        self.entry=tk.Entry(bottom,width=7,font=(FONT,11),justify='center')
        self.entry.pack(side='left',padx=4)
        self.saver=button(bottom,'保存静置对照',self.save,True)
        label(bottom,'可留空。只填量具或定位夹具给出的角度。',9,MUTED)
        self.note=label(row(),'',9,MUTED)
        self.r.protocol('WM_DELETE_WINDOW',self.close)
        self.show_history();self.r.after(70,self.poll)
    def msg(self,text,error=False):
        self.feedback.config(text=text[:85],fg=AMBER if error else TEAL)
    def disconnect(self):
        if self.port:
            self.port.close()
        if self.log:self.log.close()
        self.port=self.log=None
        self.pending.clear();self.saver.config(state='disabled')
        self.history.config(state='normal');self.connect.config(text='连接 CH340')
        self.mode.config(text='已断开  ·  保留最后读数')
    def close(self):
        self.disconnect();self.r.destroy()
    def show_history(self):
        self.disconnect(); self.model.clear(); self.offline=True
        self.mode.config(text='历史数据    /    非实时')
        self.graphname.config(text='5 分钟静置记录   ·   相对接收时间（秒）')
        self.note.config(text='历史数据来自斜放静置测试。打开实时模式前请关闭 monitor.py 等占用串口的软件。')
        try:
            self.model.chart=deque(maxlen=1500)
            for t,s in read_log(OFFLINE): self.model.add(t,s)
            self.msg('本次静置时倾角未知。两条曲线的均值差不能用作绝对角度误差。')
        except (ValueError,OSError) as exc:self.msg(str(exc),True)
        self.update()
    def toggle(self):
        if self.port:
            self.disconnect();self.msg('已停止接收，原始数据保存在 records 中。');return
        try:
            import serial
            name=monitor.detect()
            self.port=serial.Serial(name,9600,timeout=0)
            path=REC/(monitor.stamp()+'_live.txt')
            self.log=path.open('x',encoding='utf8')
            self.model=Window();self.playback=monitor.Reader(REC)
            self.alerts=0;self.last_save=None
            self.start=self.last_rx=time.monotonic();self.offline=False
            self.connect.config(text='断开连接')
            self.history.config(state='disabled')
            self.graphname.config(text='最近 60 秒   ·   主机接收时间（秒）')
            self.note.config(text='只读接收   ·   '+path.name+'   ·   连续 30 条就绪数据可保存一次静置对照。')
            self.msg('等待串口数据，请保持小板稳定。');self.update()
        except (OSError,ValueError,ImportError) as e:
            self.disconnect();self.msg('无法连接，检查 CH340 或串口占用。'+str(e),True)
            if self.offline:self.mode.config(text='历史数据    /    非实时')
    def line(self,t,s):
        if not s.startswith('BEGIN,'): self.playback.next_baseline=None
        self.model.add(t,s)
        if s.startswith('S,'):
            if self.playback.source:
                self.playback=monitor.Reader(REC);self.msg('回放不完整，请等就绪后重试。',True)
            p=self.model.last
            if p.state=='READY' and len(self.model.ready)==1:
                self.msg('设备就绪。右键短按回放，长按开启侧倾监测。')
            elif p.state!='READY':
                self.msg({'LEVEL':'保持静止，设备正在学习起始角。','ARMED':'已开启监测，向一侧缓慢倾斜。','CAPTURE':'正在采集，请保持供电。','CAL':'正在校准，保持静止。','WARMUP':'正在填充触发前的缓冲区。'}.get(p.state,'检查设备状态。'))
        elif s.startswith('ERR,'):
            self.msg('设备报告 '+s+'   '+self.model.reason,True)
            self.model.reason=''
            self.playback=monitor.Reader(REC)
        elif s.startswith('SAVE,'):
            self.msg('存档成功。' if s=='SAVE,OK' else '仅存内存，断电前请回放。',s!='SAVE,OK')
        elif s.startswith(('TILT,','BEGIN,','F,','END,')):
            if self.playback.next_baseline is not None and not s.startswith('BEGIN,'):
                self.playback.next_baseline=None
            if s.startswith(('F,','END,')) and not self.playback.source: raise ValueError('缺少记录头')
            if s=='END,300' and self.playback.baseline is not None:
                verify_replay.check_tilt(self.playback.rows,self.playback.baseline)
            with contextlib.redirect_stdout(io.StringIO()):
                path=self.playback.feed(s)
            if path:
                self.msg('回放已导出至 '+path.name)
            elif self.playback.source:self.msg(f'正在回放    {len(self.playback.rows)} / 300 帧')
    def poll(self):
        if self.port:
            try:
                now=time.monotonic()
                raw=self.port.read(4096)
                if raw:
                    self.pending.extend(raw)
                    while b'\n' in self.pending:
                        packet,_,self.pending=self.pending.partition(b'\n')
                        s=packet.decode('ascii','replace').strip()
                        t=now-self.start
                        self.log.write(f'{t:.6f} {s}\n');self.log.flush()
                        try:
                            self.line(t,s)
                            if s.startswith(('S,','F,','BEGIN,','END,','ERR,')): self.last_rx=now
                        except (ValueError,IndexError) as e:
                            self.playback=monitor.Reader(REC)
                            self.model.ready.clear()
                            self.msg('忽略不完整数据。'+str(e),True)
                    if len(self.pending)>512: self.pending.clear()
                    self.update()
                if now-self.last_rx>2.2:
                    self.model.ready.clear();self.model.last=None
                    self.saver.config(state='disabled');self.mode.config(text='信号中断  /  曲线已暂停')
                    self.msg('未收到完整状态，请检查主板供电和串口。',True)
            except OSError as e:self.disconnect();self.msg('串口或保存失败。'+str(e),True)
        self.r.after(70,self.poll)
    def update(self):
        m=self.model; p=m.last
        if self.port:
            self.mode.config(text=f'{self.port.port}    /    {p.state if p else "等待就绪"}    /    报错 {m.errors} 次')
        valid=p and p.state in ('READY','LEVEL','ARMED','CAPTURE')
        for w,v in zip(self.cards,[
            f'{p.roll:+.2f}°' if valid else '—',f'{p.acc:+.2f}°' if valid else '—',
            f'{(p.roll-p.acc):+.2f}°' if valid else '—',str(p.count) if p else '—']):
            w.config(text=v)
        self.who.config(text=f'IMU 0x{p.who}   /   Flash {p.flash}' if p else '')
        self.timer.config(text=m.perf or '状态消息约 2 Hz   ·   暂无板端采样计时数据')
        self.saver.config(state='disabled')
        if self.offline and m.chart:
            d=static(list(m.chart))
            self.stats.config(text=f'共 {d["count"]} 条状态   /   加速度角标准差  {d["acc"]["sd"]:.3f}°    /    融合角标准差  {d["roll"]["sd"]:.3f}°')
        elif self.port:
            message=f'连续就绪状态    {len(m.ready)} / {SAMPLE}'
            if len(m.ready)>=SAMPLE:
                try:
                    d=m.snapshot()
                    message=f'最近 30 条   /   融合角均值 {d["roll"]["mean"]:+.3f}°    /    标准差 {d["roll"]["sd"]:.3f}°    /    峰峰值 {d["roll"]["span"]:.2f}°'
                    self.saver.config(state='normal')
                except ValueError as ex:message=str(ex)
            self.stats.config(text=message)
        self.draw()
    def draw(self):
        c=self.plot;c.delete('all')
        w,h=c.winfo_width(),c.winfo_height()
        if w<132 or h<65:return
        pts=list(self.model.chart)
        if not pts:
            c.create_text(w/2,h/2,text='等待有效角度数据',font=(FONT,12),fill=MUTED);return
        right=300 if self.offline else max(60,pts[-1].t)
        left=0 if self.offline else right-60
        pts=[p for p in pts if p.t>=left]
        values=[a for p in pts for a in (p.acc,p.roll)]
        low,high=min(values),max(values)
        span=max(high-low,1.0)*1.25;middle=(low+high)/2
        y=lambda val:14+(h-47)*(.5-(val-middle)/span)
        x=lambda val:73+(w-98)*(val-left)/(right-left)
        for k in range(5):
            v=middle+(k-2)*span/4
            c.create_line(73,y(v),w-25,y(v),fill='#e4e4e4')
            c.create_text(64,y(v),anchor='e',text=f'{v:.2f}°',font=('Segoe UI',9),fill=MUTED)
        for k in range(6):
            t=left+k*(right-left)/5
            c.create_text(x(t),h-16,text=f'{t:.0f}',font=('Segoe UI',9),fill=MUTED)
        for idx,col,stroke in ((3,AMBER,1.4),(4,TEAL,2.4)):
            chunk=[]
            for j,p in enumerate(pts):
                if j and p.t-pts[j-1].t>.85:
                    if len(chunk)>2:c.create_line(*chunk,fill=col,width=stroke)
                    chunk=[]
                chunk.extend((x(p.t),y(p[idx])))
            if len(chunk)>2: c.create_line(*chunk,fill=col,width=stroke)
            a,b=chunk[-2:]
            c.create_oval(a-3,b-3,a+3,b+3,fill=col,outline='white')
    def save(self):
        if not self.port or time.monotonic()-self.last_rx>1.0:
            self.msg('需要实时数据。',True);return
        try:
            d=self.model.snapshot()
            stamp=self.model.ready[-1].t
            if self.last_save is not None and self.model.ready[0].t<=self.last_save:
                raise ValueError('上一段已保存，等待新的 30 条状态。')
            text=self.entry.get().strip().replace(',','.')
            ref=float(text) if text else None
            if ref is not None and not -80<=ref<=80: raise ValueError('参考角应在 ±80° 内')
            diff='' if ref is None else d['roll']['mean']-ref
            path=REC/(monitor.stamp()+'_reference.csv')
            with path.open('x',encoding='utf-8-sig',newline='') as f:
                out=csv.writer(f)
                out.writerow(['host_s','source','acc_deg','roll_deg','user_ref_deg','roll_minus_user_ref_deg'])
                for p in self.model.ready:
                    out.writerow([p.t,Path(self.log.name).name,p.acc,p.roll,ref,'' if ref is None else round(p.roll-ref,5)])
            self.last_save=stamp
            self.msg('已保存 '+path.name+('   未设置参考角' if ref is None else f'   相对参考均值差 {diff:+.3f}°'))
        except (ValueError,OSError) as exc:self.msg(str(exc),True)


if __name__=='__main__':
    REC.mkdir(exist_ok=True)
    root=tk.Tk()
    Desk(root)
    root.mainloop()
