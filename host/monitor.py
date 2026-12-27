"""Receive only. 9600 8N1. Never sends commands to the board."""
from pathlib import Path
import argparse, csv, sys, time, datetime as dt, html, math, statistics
HERE=Path(__file__).resolve().parent
def stamp():
    return dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
def detect():
    from serial.tools.list_ports import comports
    found=[p for p in comports() if p.vid==0x1a86 and p.pid in (0x7523,0x5523)]
    if len(found)!=1: raise ValueError('未找到唯一的 CH340。请先运行 python -m serial.tools.list_ports -v，对照拔插前后变化，手动传入确认的 COM 号。')
    return found[0].device
def show_status(t):
    who,jid,state,n,aa,ff=t
    allowed=jid in ('EF4017','EF6017')
    flash=jid+(' 可识别' if allowed else ' 未识别，可先做 RAM')
    status=dict(CAL='平放校准',WARMUP='填充前两秒',READY='就绪',CAPTURE='记录中，请稍候',NO_IMU='未能读取身份寄存器',IMU_ID='收到了不支持的芯片 ID',IMU_CFG='芯片已识别，配置写入或读回失败')
    status.update(LEVEL='正在测起始角，保持稳定约 1 秒',ARMED='自动监测中，向一侧缓慢倾斜')
    vals=f'加速度角 {int(aa)/100:+6.2f}°   融合角 {int(ff)/100:+6.2f}°' if state in ('READY','CAPTURE','LEVEL','ARMED') else ''
    print(f'MPU {who} | Flash {flash} | 存档 {n} | {status.get(state,state)} {vals}',flush=True)

def save(folder,source,rows,baseline=None):
    rows=[list(r) for r in rows]
    if len(rows)!=300 or any(v[0]!=i for i,v in enumerate(rows)): raise ValueError('回放不完整')
    path=folder/(stamp()+'_'+source+'.csv')
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        out=csv.writer(f)
        out.writerow(['index','t_nominal_ms','ay_raw','az_raw','gx_raw','acc_deg','roll_deg'])
        for i,ay,az,gx,aa,ff in rows: out.writerow([i,(i-200)*10,ay,az,gx,'%.2f'%(aa/100),'%.2f'%(ff/100)])
    span=max(10,math.ceil(max(abs(v[j]) for v in rows for j in (4,5))/1000)*10)
    def poly(k):
        return ' '.join(f'{60+3*i},{190-155*v[k]/(span*100):.2f}' for i,v in enumerate(rows))
    caption='手动触发或旧版记录'
    if baseline is not None:
        side=1 if rows[200][5]>=baseline else -1
        edge=min(side*(r[5]-baseline) for r in rows[180:201])
        caption=(f'自动侧倾 · 起始角 {baseline/100:+.2f}° · 触发时相对变化 {(rows[200][5]-baseline)/100:+.2f}° · '
                 f'触发前 0.20 秒至触发帧共 21 个采样点，同方向最小偏移 {edge/100:.2f}°')
    htmltext=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>黑匣子 | {source} | 300 帧</title>
<style>body{{margin:4vw auto;max-width:980px;padding:0 24px;color:#2e2e2e;background:#f4f4f4;font:16px/1.6 "Segoe UI","Microsoft YaHei",sans-serif}}h1{{line-height:1.3}}section{{padding:16px;background:white;border-radius:16px}}svg{{width:100%;height:auto}}input{{width:95%;accent-color:#646464}}.a{{color:#5c5c5c}}.b{{color:#595959}}small{{color:#565656}}</style>
<h1>事件回放 · {source}</h1><p>{caption}</p><p>共 300 帧，按标称 100 Hz 显示。虚线为触发帧，记录从触发前 2 秒到触发后 0.99 秒。</p>
<section><span class="a">━ 加速度角</span>　<span class="b">━ 互补滤波横滚角</span>
<svg viewBox="0 0 990 395"><rect x="60" y="35" width="900" height="310" fill="#f5f5f5"/>
<path d="M60 35V345H960M60 190H960" fill="none" stroke="#8c8c8c"/><path d="M660 30V345" stroke="#646464" stroke-dasharray="6 4"/>
<g fill="#4c4c4c" font-size="16"><text x="4" y="46">+{span}°</text><text x="18" y="195">0°</text><text x="4" y="346">−{span}°</text>
<text x="50" y="372">−2 s</text><text x="346" y="372">−1 s</text><text x="630" y="372">0 · 触发</text><text x="910" y="372">+1 s</text></g>
<polyline points="{poly(4)}" stroke="#797979" fill="none" stroke-width="2.4"/><polyline points="{poly(5)}" stroke="#646464" fill="none" stroke-width="2.6"/>
<path id="cursor" d="M0 35V345" stroke="#282828" stroke-width="2"/></svg><input id="seek" type="range" min="0" max="299" value="200"><p id="reading"></p></section>
<p>文件 {html.escape(path.name)}</p><small>仅有序号连续性与帧格式检查。两条曲线来自同一传感器，二者的差值不代表绝对误差。RAM 记录不能证明断电保留。</small>
<script>const d={rows},s=document.querySelector('#seek');s.oninput=()=>{{let i=+s.value; document.querySelector('#cursor').setAttribute('transform','translate('+(60+i*3)+' 0)');document.querySelector('#reading').textContent='帧 '+i+'　'+((i-200)*10)+' ms　加速度角 '+(d[i][4]/100).toFixed(2)+'°　融合角 '+(d[i][5]/100).toFixed(2)+'°'}};s.oninput();</script></html>'''
    path.with_suffix('.html').write_text(htmltext,encoding='utf8')
    print(f'收齐 300 帧 · {source} · 表格和曲线 → {path.with_suffix(".html")}')
    if source=='FLASH':
        prior=sorted(p for p in folder.glob('*_FLASH.csv') if p!=path)
        if prior:
            same=prior[-1].read_bytes()==path.read_bytes()
            print('与上次 FLASH 导出逐字节'+('一致。请另确认两次之间确实断过电。' if same else '不同。若中间没新增记录，请检查数据。'))
    return path

class Reader:
    def __init__(self,out):
        self.out=out
        self.source=None
        self.rows=[]
        self.baseline=None
        self.next_baseline=None
    def feed(self,s):
        parts=s.split(',')
        if parts[0]=='TILT' and not self.source:
            self.next_baseline=None
            if len(parts)!=2 or not -2500<=int(parts[1])<=2500: raise ValueError('无效的侧倾基准')
            self.next_baseline=int(parts[1])
        elif parts[0]=='ARM' and not self.source:
            print(f'自动监测已开启，握持基准 {int(parts[1])/100:+.2f}°，60 秒内向一侧倾斜约 40°，保持约 1 秒。',flush=True)
        elif parts[0]=='BEGIN':
            self.baseline,self.next_baseline=self.next_baseline,None
            self.source=None
            if len(parts)!=4 or parts[1] not in ('RAM','FLASH') or parts[2:]!=['300','200']: raise ValueError('未知记录头')
            self.source=parts[1]; self.rows=[]
            print('开始回放',self.source,'，请勿断电或再按键。')
        elif parts[0]=='F' and self.source:
            row=list(map(int,parts[1:]))
            if len(row)!=6 or row[0]!=len(self.rows) or row[0]>=300 or any(abs(x)>32768 or x>32767 for x in row[1:]):
                raise ValueError('帧序号或内容异常，请再按一次 PB0')
            self.rows.append(row)
        elif parts[0]=='END' and self.source:
            a,self.source=self.source,None
            if parts!=['END','300']: raise ValueError('尾帧异常')
            return save(self.out,a,self.rows,self.baseline)
        elif self.source:
            raise ValueError('回放中断，请在 READY 后重试')
        elif parts[0]=='S' and len(parts)==7: show_status(parts[1:])
        elif s=='SAVE,OK': print('已写入并读回验证。平放静置至 READY，短按 PB0 导出。')
        elif s=='SAVE,RAM_ONLY': print('本次只存入 RAM，请保持供电，静置至 READY 再按 PB0。')
        elif parts[0]=='ERR': print(s,{'ERR,NO_RECORD':'无可读记录','ERR,TIMING':'采样超时，检查接线或调试状态','ERR,IMU_READ':'读取中断，请断电检查传感器','ERR,FLASH_READ':'校验未通过，请不要再写入'}.get(s,'检查接线'))
        elif parts[0] in ('PERF','FAULT'): print(s)
        elif parts[0]!='F': print('收到未识别的数据',repr(s[:72]))

def main():
    import serial
    p=argparse.ArgumentParser()
    p.add_argument('port',nargs='?')
    port=p.parse_args().port or detect()
    out=HERE.parent/'records'; out.mkdir(exist_ok=True)
    buf=Reader(out)
    print(f'接收 {port}，9600 8N1。退出按 Ctrl+C。请先静置传感器。')
    with serial.Serial(port,9600,timeout=2) as uart, (out/(stamp()+'_serial.txt')).open('x',encoding='utf8') as raw:
        while True:
            data=uart.readline(180)
            if not data:
                print('暂无串口数据。确认主板已运行、PA9 到 RXD、共地，且没有打开其他串口软件。')
                continue
            s=data.decode('ascii',errors='replace').strip()
            raw.write(s+'\n');raw.flush()
            try: buf.feed(s)
            except ValueError as e:
                buf.source=None
                print('该记录未通过检查',e)
if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: print('已停止接收。')
    except (OSError,ValueError,ImportError) as e: print('停止',e);sys.exit(1)
