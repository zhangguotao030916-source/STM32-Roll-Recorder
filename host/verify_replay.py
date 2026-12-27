"""Read exported frames and check the automatic trigger, offline."""
import csv
from decimal import Decimal
def require(ok, message):
    if not ok: raise ValueError(message)
def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows=list(csv.DictReader(f))
    require(len(rows)==300,'CSV 不是 300 帧')
    result=[]
    for i,r in enumerate(rows):
        require(int(r['index'])==i and int(r['t_nominal_ms'])==(i-200)*10, f'CSV 时间或序号错误 {i}')
        pair=[Decimal(r[x])*100 for x in ('acc_deg','roll_deg')]
        require(all(v==int(v) for v in pair),'角度不是 0.01 度的整数倍')
        result.append((i,int(r['ay_raw']),int(r['az_raw']),int(r['gx_raw']),*map(int,pair)))
    return result
def check_tilt(data,zero):
    """Recheck the signed threshold and the YZ gate in src/tilt.h."""
    require(len(data)==300 and -2500<=zero<=2500,'数据长度或基准角异常')
    def direction(row):
        _,ay,az,_,_,angle=row
        if ay*ay+az*az<8192*8192: return 0
        delta=angle-zero
        return int(delta>=3000)-int(delta<=-3000)
    sign=direction(data[200])
    require(sign!=0 and all(direction(r)==sign for r in data[180:201]),'21 帧未全部满足同侧角差和 YZ 投影条件')
    require(direction(data[179])!=sign,'同向合格区间早于预期，请检查触发时序')
    return (min(sign*(r[-1]-zero) for r in data[180:201])/100,
            min((r[1]**2+r[2]**2)**0.5 for r in data[180:201])/16384)
