"""Read existing CH340 logs or timestamped bench observations. No device I/O."""
from pathlib import Path
import math, statistics as stats, re
from typing import NamedTuple
APP=Path(__file__).resolve().parents[1]

class Point(NamedTuple):
    t: float
    state: str
    count: int
    acc: float
    roll: float
    who: str
    flash: str

def status(t,s):
    fields=s.split(',')
    if len(fields)!=7 or fields[0]!='S': raise ValueError('status')
    _,who,flash,state,n,a,r=fields
    if not re.fullmatch('[0-9A-F]{2}',who) or not re.fullmatch('[0-9A-F]{6}',flash): raise ValueError('id')
    if not 0<=int(n)<=16 or not -18000<=int(a)<=18000 or not -32768<=int(r)<=32767: raise ValueError('range')
    if not math.isfinite(t): raise ValueError('time')
    return Point(t,state,int(n),int(a)/100,int(r)/100,who,flash)

def timing(s):
    k,n,lo,hi,total,late,read=s.split(',')
    n,lo,hi,total,late,read=map(int,(n,lo,hi,total,late,read))
    if k!='PERF' or n!=500 or not 0<lo<=total/n<=hi or min(late,read)<0: raise ValueError('PERF')
    return n,lo,hi,total,late,read

def series(v):
    mu=stats.fmean(v)
    return dict(mean=mu,sd=stats.pstdev(v),low=min(v),high=max(v),span=max(v)-min(v),
                p95_dev=sorted(abs(i-mu) for i in v)[math.ceil(.95*len(v))-1])

def static(points):
    points=list(points)
    if len(points)<2: raise ValueError('状态数量不足')
    if len(set((p.state,p.who,p.flash,p.count) for p in points))!=1 or points[0].state!='READY':
        raise ValueError('状态变化，请重新选择区间')
    gaps=[b.t-a.t for a,b in zip(points,points[1:])]
    if min(gaps)<=0 or max(gaps)>.85: raise ValueError('状态流不连续')
    a=series([p.acc for p in points])
    f=series([p.roll for p in points])
    return dict(count=len(points),span_s=points[-1].t-points[0].t,stored=points[0].count,
                acc=a,roll=f,mean_gap_ms=stats.fmean(gaps)*1000,max_gap_ms=max(gaps)*1000,
                delta=f['mean']-a['mean'],sd_drop=100*(1-f['sd']/a['sd']) if a['sd'] else None)

def read_log(path):
    events=[]
    for l in path.read_text(encoding='utf8').splitlines():
        if not l.strip(): continue
        stamp,s=l.split(' ',1)
        t=float(stamp)
        if not math.isfinite(t) or t<0 or (events and events[-1][0]>t): raise ValueError('invalid timestamps')
        events.append((t,s))
    return events
