"""从单一标的、升序、同口径收盘日线计算观察字段。Python 3.9+"""
import argparse,csv,datetime,math,sys,json
from statistics import mean
def ema(old,cur,n):
    return cur if old is None else old+(cur-old)*2/(n+1)
def compute(path,cut=None):
    prices=[];vol=[];lo=[];hi=[];dprev=None
    a=b=signal=w=w2=None;k=d=50.;valid=0;last=None
    with open(path,encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f)
        req='date open high low close volume'.split()
        if not r.fieldnames or not set(req)<=set(r.fieldnames):raise ValueError('缺列 '+','.join(req))
        for i,row in enumerate(r,2):
            dt=datetime.date.fromisoformat(row['date'])
            if dprev and dt<=dprev:raise ValueError(f'第{i}行日期重复或乱序')
            dprev=dt
            if cut and dt>cut:continue
            o,h,l,c,v=map(lambda x:float(row[x]),req[1:])
            if not all(math.isfinite(x) for x in [o,h,l,c,v]) or min(o,c,l)<=0 or l>min(o,c) or h<max(o,c) or v<0:
                raise ValueError(f'第{i}行价格或成交量无效')
            prices.append(c);lo.append(l);hi.append(h);vol.append(v)
            a=ema(a,c,12);b=ema(b,c,26);dif=a-b;signal=ema(signal,dif,9)
            w=ema(w,c,10);w2=ema(w2,w,10)
            if len(prices)>=9:
                floor=min(lo[-9:]);cap=max(hi[-9:])
                if cap>floor:
                    rsv=100*(c-floor)/(cap-floor)
                    k=(2*k+rsv)/3;d=(2*d+k)/3;valid+=1
            def ma(n):return mean(prices[-n:]) if len(prices)>=n else None
            last=dict(date=str(dt),bars=len(prices),close=c,MA5=ma(5),MA20=ma(20),MA60=ma(60),
                K=k if valid else None,D=d if valid else None,J=3*k-2*d if valid else None,
                DIF=dif,DEA=signal,MACD_hist=2*(dif-signal),double_EMA10=w2,
                BBI=mean(ma(n) for n in [3,6,12,24]) if len(prices)>=24 else None,
                vol_vs_prior5=v/mean(vol[-6:-1]) if len(vol)>=6 and sum(vol[-6:-1])>0 else None)
    if not last:raise ValueError('截止日内没有数据')
    last['warmup']=len(prices)<120
    return {k:round(v,6) if isinstance(v,float) else v for k,v in last.items()}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv');p.add_argument('--as-of',type=datetime.date.fromisoformat)
    a=p.parse_args()
    try:print(json.dumps(compute(a.csv,a.as_of),indent=2,allow_nan=False))
    except (ValueError,OSError,TypeError,KeyError) as exc:p.error(str(exc))
