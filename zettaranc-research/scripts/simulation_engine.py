"""纯内存连续账户，按本地收盘事件推进。仅开盘执行昨日已冻结的计划。"""
from collections import defaultdict
import csv
from io import StringIO
from datetime import date
from decimal import Decimal as D, localcontext
import re

from paper_store import check
from quote_identity import check_columns, check_symbol
from paper_engine import close_trigger, halted, sector_key
import quotes
import simulation_calendar as clock

import simulation_limits as limits

LEGACY_SCHEMA = "continuous-1"
PRIOR_SCHEMA = "continuous-2"
CLOSE_SCHEMA = "continuous-3"
VERIFIED_SCHEMA = "continuous-4"
SCHEMA = "continuous-5"
SCHEMAS = (LEGACY_SCHEMA, PRIOR_SCHEMA, CLOSE_SCHEMA, VERIFIED_SCHEMA, SCHEMA)
TYPES = {"bar","buy","sell","seed","cash","split","dividend","settle","cancel","watch","stop","tick"}
COMMON = {"kind","date","symbol","note"}
EXTRA = {"bar":{"open","close","high","low","volume","flag","close_flag","basis"},
         "buy":{"qty","stop","lot","sector","days","link","unit"},
         "seed":{"qty","stop","lot","sector","cost","days","unit"},
         "sell":{"qty"}, "cash":{"amount"}, "dividend":{"amount","pay"},
         "settle":{"amount"}, "split":{"ratio","lot"}, "watch":{"link"}, "stop":{"stop"}}
HEADER = "date,kind,symbol,open,high,low,close,volume,flag,qty,stop,lot,sector,days,cost,amount,pay,ratio,note,close_flag"
ZERO = D(0)


def num(x, name, least=0, high=10**12, integer=False):
    text = str(x)
    check(len(text)<=50 and re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,2})?",text),
          name+" 需要有效数字")
    n = D(text)
    check(least<=n<=high and (not integer or n==int(n)), name+" 超出范围或不是有效股数")
    return int(n) if integer else n


def label(x, name, n=300):
    check(isinstance(x,str) and x.strip() and len(x)<=n and all(c.isprintable() for c in x),name+" 为空或格式不符")
    return x.strip()


def settings(raw):
    defaults = dict(market="US", cash=100000, risk=2, cap=20, sector_cap=40, reserve=10,
                    fee=5, minimum=0, tax=0, slip=5, days=20, strict=False, forward=False,
                    basis="raw", benchmark="", blocked_shock=20, participation=0)
    check(isinstance(raw,dict) and raw.keys()<=defaults.keys(), "未知账户参数")
    cfg = dict(defaults,**raw)
    m = cfg["market"]
    check(m in clock.CURRENCIES and cfg["basis"] in ("raw","split","qfq","total"), "未知市场或价格口径")
    check(all(type(cfg[k]) is bool for k in ("forward","strict")), "请确认成交和登记条件")
    cfg["cash"]=num(cfg["cash"], "初始现金",1)
    cfg["days"]=num(cfg["days"],"持有期",0,1000,True)
    for k in ("risk","cap","sector_cap"):
        cfg[k]=num(cfg[k], "风险或集中度百分比",D("0.001"),100)
    cfg["reserve"]=num(cfg["reserve"],"现金保留比例",0,99)
    for k in ("fee","tax","slip"):
        cfg[k]=num(cfg[k],"费率基点",0,1000)
    cfg["minimum"]=num(cfg["minimum"],"最低手续费",0,10**6)
    cfg["blocked_shock"]=num(cfg["blocked_shock"],"受阻压力跌幅",1,100)
    cfg["participation"]=num(cfg["participation"],"单日成交参与上限",0,100)
    if cfg["benchmark"]:
        cfg["benchmark"]=clock.symbol(m,cfg["benchmark"])
    return cfg


def table(raw, code="", *, start=None,end=None):
    result = []
    aliases = None
    for line,r in enumerate(clock.rows(raw),2):
        if code:
            day = clock.paper._day(r.get("date"))
            if (start and day<start) or (end and day>end):
                continue
            if aliases is None:
                # 日历读入器会省略空单元格，按原始列名恢复显式声明却未填的身份。
                header = next(csv.reader(StringIO(raw.lstrip("\ufeff")),strict=True))
                aliases = check_columns(header)
            if aliases:
                check_symbol({key:r.pop(key,None) for key in aliases},code,line)
            check(r.get("kind","bar")=="bar","单标的 CSV 不允许夹带其他操作")
            r.update(kind="bar",symbol=code)
        result.append(r)
    check(result,"CSV 没有记录")
    return result


def parse_bar(r):
    flag=r.get("flag","")
    check(flag in ("","open","halt","limit_up","limit_down"),"交易状态无效")
    if "volume" in r:
        v=num(r["volume"],"成交量",0,10**18)
        if not v:
            check(flag in ("","halt"),"零成交与交易状态冲突")
            flag="halt"
        else:
            check(flag!="halt","停牌与成交量冲突")
    p={k:num(r[k],k,D("0.00000001")) for k in ("open","high","low","close") if k in r}
    check(flag=="halt" or {"open","close"}<=p.keys(),"非停牌日需要开盘、收盘")
    if {"open","close"}<=p.keys():
        check(p.get("high",10**12)>=max(p["open"],p["close"]) and
              p.get("low",0)<=min(p["open"],p["close"]), "开收盘价超出当日区间")
    bar=dict(o=p.get("open"),c=p.get("close"),flag=flag)
    if "close_flag" in r:
        status=r["close_flag"]
        check(status in ("open","limit_up","limit_down","halt"),"收盘交易状态无效")
        check(flag!="halt" or status=="halt","全天停牌不能同时标为收盘交易")
        if status!=flag:
            bar["close_flag"]=status
    return bar


def qty(x):
    return num(x,"股数",1,10**12,True)


def unit(m, r):
    v = r.get("lot",clock.DEFAULT_LOT[m])
    check(v is not None,"港股交易单位须核实，不能假定 100 股")
    return num(v,"交易单位",1,1000000,True)


def intervals(curve, fills, stale):
    """从首日收盘起分块，不在事后选择起点，所有区间均纳入覆盖统计。"""
    result=[]
    assumed={x["date"] for x in fills if x["assumed"]}
    for n in (5,10,20,60):
        windows=[]
        for i in range(0,len(curve)-1,n):
            block=curve[i:i+n+1]
            a,b=block[0],block[-1]
            flags=[x["date"] for x in block[1:] if x["date"] in assumed]
            paused=[x["date"] for x in block if x["date"] in stale]
            full=len(block)==n+1
            gain=relative=None
            if full and a["change"]>-100:
                gain=((100+b["change"])/(100+a["change"])-1)*100
                if a["benchmark"] is not None and a["benchmark"]>-100 and b["benchmark"] is not None:
                    relative=gain-((100+b["benchmark"])/(100+a["benchmark"])-1)*100
            windows.append(dict(start=a["date"],end=b["date"],days=len(block)-1,complete=full,
                                assumed=flags,stale=paused,change=gain,excess=relative))
        changes=[w["change"] for w in windows if w["change"] is not None]
        gaps=[w["excess"] for w in windows if w["excess"] is not None]
        result.append(dict(horizon=n,complete=sum(w["complete"] for w in windows),
                           partial=sum(not w["complete"] for w in windows),observed=len(changes),
                           assumed=sum(bool(w["assumed"]) for w in windows),
                           stale=sum(bool(w["stale"]) for w in windows),
                           losses=sum(x<0 for x in changes),paired=len(gaps),
                           mean=sum(changes)/len(changes) if changes else None,
                           excess=sum(gaps)/len(gaps) if gaps else None,windows=windows))
    return result


class Account:
    def __init__(self, config, calendars=None):
        self.cfg=settings(config)
        self.m=self.cfg["market"]
        self.calendars=calendars or {}
        self.cash=self.start=self.net_in=self.cfg["cash"]
        self.realized=self.fees=self.dividends=self.slippage=self.unpaid=self.opening_gain=ZERO
        self.high=self.unit=D(1)
        self.dd=ZERO
        self.curve=[]
        self.lots=[]
        self.orders=[]
        self.pending={}
        self.div_due=[]
        self.fills=[]
        self.notes=[]
        self.stale=set()
        self.prior_close_halts=set()
        self.actions=[]
        self.benchmark_base=None
        self.benchmark_units=D(1)
        self.benchmark_income=ZERO
        self.benchmark_last=None
        self.benchmark_block=None
        self.benchmark_checked=None
        self.previous_volume={}
        self.volume={}
        self.schema=SCHEMA
        self.legacy=False
        self.opening=False
        self.legacy_batches=0
        self.missed=[]
        self.unpriced=defaultdict(list)
        self.observe=[]
        self.deferred=set()
        self.day=None
        self.bars={}
        self.plan_days=set()
        self.links=set()
        self.sealed=[]
        self.new_day=False

    @property
    def closing_status(self):
        return self.schema in (CLOSE_SCHEMA, VERIFIED_SCHEMA, SCHEMA)

    @property
    def verified_close(self):
        return self.schema in (VERIFIED_SCHEMA, SCHEMA)

    def sector(self, value):
        return sector_key(value) if self.schema == SCHEMA else value

    def note(self,s,msg):
        self.notes.append(dict(date=self.day,symbol=s,message=msg))

    def action(self,r,amount=ZERO):
        self.actions.append(dict(date=self.day,kind=r["kind"],symbol=r.get("symbol",""),
                                 amount=amount,note=r.get("note",""),link=r.get("link")))

    def held(self,s):
        return [x for x in self.lots if x["symbol"]==s]

    def fee(self,gross,sell):
        return max(self.cfg["minimum"],gross*self.cfg["fee"]/10000)+(gross*self.cfg["tax"]/10000 if sell else ZERO)

    def execution(self,p,sell):
        return p*(1+(-1 if sell else 1)*self.cfg["slip"]/10000)

    def risk(self,x):
        value=x["mark"]*x["qty"]
        stop=x["stop"]
        if not self.legacy and limits.locked(self,x):
            stop=limits.pressure_stop(x["mark"],stop,self.cfg["blocked_shock"])
        worst=self.execution(stop,True)*x["qty"]
        return max(ZERO,value-worst+self.fee(worst,True))

    def values(self):
        exposure=sum((x["mark"]*x["qty"] for x in self.lots),ZERO)
        risk=sum((self.risk(x) for x in self.lots),ZERO)
        return self.cash+self.unpaid+exposure, exposure, risk

    def capacity(self,o,p,opening=False):
        """收盘冻结上限。次开只使用当时已知的价格和前一日成交量。"""
        if not self.legacy:
            return limits.capacity(self,o,p,opening)
        # 旧链按其原始单独账户约束重放。
        cfg=self.cfg
        equity,_,risk=self.values()
        same=sum((x["mark"]*x["qty"] for x in self.held(o["symbol"])),ZERO)
        sector=sum((x["mark"]*x["qty"] for x in self.lots if x["sector"]==o["sector"]),ZERO)
        room=min(self.cash-equity*cfg["reserve"]/100,
                 equity*cfg["cap"]/100-same, equity*cfg["sector_cap"]/100-sector)
        budget=equity*cfg["risk"]/100-risk
        buy=self.execution(p,False)
        stop=self.execution(o["stop"],True)
        lot=o["lot"]
        upper=min(int(max(ZERO,room)/buy),o["qty"])//lot if p>o["stop"] else 0
        low=0
        while low<upper:
            mid=(low+upper+1)//2
            n=mid*lot
            cost=n*buy+self.fee(n*buy,False)
            loss=cost-n*stop+self.fee(n*stop,True)
            if cost<=room and loss<=budget:
                low=mid
            else:
                upper=mid-1
        return low*lot

    def order(self,s,side,n,reason,**kw):
        o=dict(id=len(self.orders)+1,date=self.day,symbol=s,side=side,qty=n,reason=reason,
               state="待下次开盘",filled=0,recorded=self.stamp.isoformat(),**kw)
        self.orders.append(o)
        self.pending[s]=o
        return o

    def split(self,r):
        s=r["symbol"]
        check(self.cfg["basis"]=="raw","仅原始价账户可手动拆合股，避免复权重复计算")
        ratio=num(r.get("ratio"),"拆后股数比",D("0.000001"),1000000)
        if not self.legacy and s==self.cfg["benchmark"]:
            check(self.curve,"基准首日收盘已反映行动，不应再调整")
            if ratio==1:
                label(r.get("note"),"无拆股异常变动的核验依据")
            self.benchmark_checked=self.day
            self.benchmark_units*=ratio
            self.action(r,ratio)
            return
        if s in self.previous_volume:
            self.previous_volume[s]*=ratio
        targets=self.held(s)+([self.pending[s]] if s in self.pending else [])
        check(targets,"拆股日没有对应持仓或计划")
        for x in targets:
            n=x["qty"]*ratio
            check(n==int(n) and n<=10**12,"拆合股后产生零碎股或股数过大，需单独核对")
            x["qty"]=int(n)
            for k in ("mark","stop"):
                if k in x:
                    x[k]/=ratio
            if "lot" in r:
                x["lot"]=unit(self.m,r)
            if x.get("side")=="buy":
                x["qty"]=x["qty"]//x["lot"]*x["lot"]
        self.action(r,ratio)

    def dividend(self,r):
        check(self.cfg["basis"] in ("raw","split"),"前复权或总回报序列不能再加分红")
        if not self.legacy and r["symbol"]==self.cfg["benchmark"]:
            check(self.curve,"基准首日收盘已反映行动，不应再调整")
            per=num(r.get("amount"),"每股基准净派息",D("0.00000001"))
            self.benchmark_income+=per*self.benchmark_units
            self.action(r,per)
            return
        n=sum(x["qty"] for x in self.held(r["symbol"]))
        check(n,"除息日开盘前需有持仓")
        per=num(r.get("amount"),"税后每股股息",D("0.00000001"))
        amount=per*n
        payday=str(clock.paper._day(r.get("pay",self.day)))
        check(payday>=self.day,"到账日不能早于除息日")
        self.unpaid+=amount
        self.dividends+=amount
        self.div_due.append(dict(symbol=r["symbol"],date=payday,amount=amount))
        self.action(r,amount)

    def sell(self,o,n,p,assume,settle=False):
        s=o["symbol"]
        price=p if settle else self.execution(p,True)
        fees=ZERO if settle else self.fee(price*n,True)
        credit=price*n-fees
        check(self.cash+credit>=0,"卖出费用超过可用资金，请先核对费用和余额")
        self.cash+=credit
        remaining=n
        basis=ZERO
        # 自动到期只卖指定批次，手工减仓按开仓先后。
        for x in self.held(s):
            if not remaining:
                break
            if "ids" in o and x["id"] not in o["ids"]:
                continue
            take=min(x["qty"],remaining)
            cost=x["basis"] if take==x["qty"] else x["basis"]*take/x["qty"]
            x["qty"]-=take
            x["basis"]-=cost
            basis+=cost
            remaining-=take
        check(not remaining,"持仓不足，无法模拟卖出")
        self.lots=[x for x in self.lots if x["qty"]]
        gain=credit-basis
        self.realized+=gain
        self.fill(o,n,p,price,fees,gain,assume)

    def fill(self,o,n,p,price,fees,gain,assume):
        self.fees+=fees
        self.slippage+=abs(p-price)*n
        o.update(state="已成交" if n==o["qty"] else "部分成交，余量撤销",filled=n,end=self.day)
        self.fills.append(dict(date=self.day,symbol=o["symbol"],order=o["id"],side=o["side"],qty=n,
                               price=price,open=p,fees=fees,gain=gain,cash=self.cash,assumed=assume))
        self.pending.pop(o["symbol"])

    def match(self,o,bar):
        sell=o["side"]=="sell"
        s=o["symbol"]
        flag=bar["flag"]
        block=""
        if not flag and self.cfg["strict"]:
            block="缺交易状态"
        elif flag=="halt" or (flag=="limit_down" if sell else flag=="limit_up"):
            block={"halt":"停牌","limit_down":"跌停","limit_up":"涨停"}[flag]
        if block:
            if flag=="halt":
                self.stale.add(self.day)
            o.update(state=block+("，顺延" if sell else "，失效"))
            self.note(s,o["state"])
            if sell:
                self.deferred.add(s)
            else:
                self.pending.pop(s)
            return
        p=bar["o"]
        if sell:
            if self.legacy:
                self.sell(o,o["qty"],p,not flag)
            else:
                limits.execute_sale(self,o,p,not flag)
            return
        n=self.capacity(o,p,True)
        if not n:
            o.update(state="开盘不高于防线" if p<=o["stop"] else "开盘预算不足一手")
            if not self.legacy and p>o["stop"] and o.get("open_check"):
                o["state"]="开盘未成交 · "+o["open_check"]["reason"]
            self.pending.pop(s)
            return
        price=self.execution(p,False)
        fee=self.fee(n*price,False)
        cost=n*price+fee
        self.cash-=cost
        self.lots.append(dict(id=o["id"],symbol=s,qty=n,mark=p,basis=cost,sector=o["sector"],
                              stop=o["stop"],lot=o["lot"],date=self.day,age=0,days=o["days"]))
        self.fill(o,n,p,price,fee,None,not flag)

    def process_open(self,items):
        actions=[r for r in items if r["kind"] in ("split","dividend","settle")]
        check(len({(r["kind"],r["symbol"]) for r in actions})==len(actions),"同日同股公司行动重复")
        for r in actions:
            s=r["symbol"]
            if r["kind"]=="dividend":
                self.dividend(r)
        for r in actions:
            s=r["symbol"]
            if r["kind"]=="split":
                self.split(r)
            if r["kind"]=="settle":
                label(r.get("note"),"清算依据")
                n=sum(x["qty"] for x in self.held(s))
                check(n and s not in self.bars,"清算须有此前持仓且当日不能同时有报价")
                if s in self.pending:
                    self.pending.pop(s).update(state="清算取消")
                o=self.order(s,"settle",n,r["note"])
                self.sell(o,n,num(r.get("amount"),"每股清算净额"),False,True)
                self.action(r,n*num(r["amount"],"每股清算净额"))
        for pay in list(self.div_due):
            if pay["date"]<=self.day:
                self.cash+=pay["amount"]
                self.unpaid-=pay["amount"]
                self.div_due.remove(pay)
                self.action(dict(kind="received",symbol=pay["symbol"]),pay["amount"])
        required={x["symbol"] for x in self.lots}|set(self.pending)
        missing=required-set(self.bars)
        check(not missing,self.day+" 缺开盘或交易状态，补齐后再推进 "+", ".join(sorted(missing)))
        for x in self.lots:
            bar=self.bars[x["symbol"]]
            if bar["flag"]!="halt":
                x["mark"]=bar["o"]
        for o in sorted(self.pending.values(),key=lambda x:(x["side"]=="buy",x["id"])):
            self.match(o,self.bars[o["symbol"]])

    def position(self,r,seed):
        s=r["symbol"]
        close=self.bars.get(s,{}).get("c")
        if r.get("link"):
            original=num(r["link"]["close"],"原判断收盘价",D("0.00000001"))
            check(close and abs(close-original)<=original*D("0.0000001"),"收盘价与原判断不一致")
        check(close and not halted(self.bars[s]), s+" 需要同日有效收盘价")
        check(s!=self.cfg["benchmark"], "基准与持仓标的必须分开")
        if s in self.pending and not seed and "link" in r:
            self.action(dict(r,kind="watch",note="已有待执行计划，关联判断仅留痕"))
            self.links.add(r["link"]["id"])
            return
        check(s not in self.pending,s+" 已有待执行计划，请先核对")
        lot=unit(self.m,r)
        raw_sector=r.get("sector","未分类")
        if self.schema == SCHEMA and (raw_sector is None or isinstance(raw_sector,str) and not raw_sector.strip()):
            raw_sector="未分类"
        sector=label(raw_sector,"行业",40)
        stop=num(r.get("stop"),"防线",D("0.00000001"))
        n=qty(r["qty"]) if "qty" in r else 10**12
        days=num(r.get("days",self.cfg["days"]),"持有天数",0,1000,True)
        check(all(self.sector(x["sector"])==self.sector(sector) and x["lot"]==lot for x in self.held(s)),
              "加仓行业及每手股数须与已有仓位一致")
        if seed:
            check((not self.curve or self.curve[0]["date"]==self.day) and "qty" in r and not self.held(s),
                  "只在首个账户日按证券录入一次期初余额")
            cost=num(r.get("cost"),"期初单位成本",D("0.00000001"))
            check(stop<close,"期初防线应低于当前价")
            self.start+=n*close
            self.net_in+=n*close
            self.opening_gain+=n*(close-cost)
            self.lots.append(dict(id=-(len(self.lots)+1),symbol=s,qty=n,basis=n*cost,stop=stop,lot=lot,
                                  mark=close,sector=sector,date=self.day,age=0,days=days))
            self.action(r,n*cost)
            return
        check(stop<close,"买入计划防线须低于收盘价")
        check("qty" not in r or n%lot==0, "数量须为交易单位整数倍")
        original=r.get("link")
        o=self.order(s,"buy",n,r.get("note","收盘计划"),stop=stop,lot=lot,sector=sector,days=days,
                     requested=r.get("qty"),link=original,unit=r.get("unit","手填或按市场默认"))
        o["qty"]=self.capacity(o,close)
        if not self.legacy:
            self.observe.append(o)
        if not o["qty"]:
            self.pending.pop(s)
            o.update(state="收盘预算不足一手" if self.legacy else
                     "收盘未下单 · "+o["close_check"]["reason"])
        if original:
            self.links.add(original["id"])

    def close_orders(self,items):
        for r in items:
            kind,s=r["kind"],r.get("symbol")
            if kind=="watch":
                if "link" in r:
                    self.links.add(r["link"]["id"])
                self.action(r)
            elif kind=="stop":
                n=num(r.get("stop"),"新防线",D("0.00000001"))
                check(self.held(s) and s not in self.pending,"变更防线须有持仓且没有待执行计划")
                for x in self.held(s):
                    check(n>=x["stop"] and n<x["mark"],"防线只能上调且低于最近市价")
                    x["stop"]=n
                self.action(r,n)
            elif kind=="buy":
                self.position(r,False)
            elif kind=="cancel":
                o=self.pending.get(s)
                check(o and "ids" not in o, "缺少可撤销的手动计划，自动防线和到期退出不允许取消")
                self.pending.pop(s).update(state="主动取消")
                self.action(r)
            elif kind=="sell":
                held=self.held(s)
                prev=self.pending.get(s)
                if (not self.legacy and prev and prev.get("state")=="自动退出不足整手，待核"
                        and qty(r.get("qty",sum(x["qty"] for x in held)))==sum(x["qty"] for x in held)):
                    self.pending.pop(s).update(state="改为手动全部清仓")
                check(held and s not in self.pending,"卖出需要持仓且没有其他待执行计划")
                count=sum(x["qty"] for x in held)
                n=qty(r.get("qty",count))
                check(n<=count and (n==count or n%held[0]["lot"]==0),"卖出不得超持仓，零股须一次清仓")
                self.order(s,"sell",n,r.get("note","手动减仓"))
        def reached(x):
            if not self.verified_close:
                return x["mark"]<=x["stop"]
            bar=self.bars[x["symbol"]]
            return close_trigger(x["mark"],x["stop"],bar.get("close_flag",bar["flag"]))

        for s in sorted({x["symbol"] for x in self.lots}):
            triggered=[x for x in self.held(s) if reached(x) or x["days"] and x["age"]>=x["days"]]
            if not triggered:
                continue
            if s in self.pending and "ids" in self.pending[s]:
                active=self.pending[s]
                triggered=[x for x in self.held(s) if x in triggered or x["id"] in active["ids"]]
                if len(triggered)==len(active["ids"]):
                    continue
                active.update(state="更多批次触发，合并退出")
                self.pending.pop(s)
            if s in self.pending:
                # 风控触发优先，不能用加仓覆盖离场。
                previous=self.pending.pop(s)
                if previous["side"]=="sell" and previous["qty"]==sum(x["qty"] for x in self.held(s)):
                    triggered=self.held(s)
                previous["state"]="自动退出优先"
            reason="收盘触线" if any(reached(x) for x in triggered) else "观察期已满"
            self.order(s,"sell",sum(x["qty"] for x in triggered),reason,ids=[x["id"] for x in triggered])

    def snapshot(self,items):
        eq,exposure,risk=self.values()
        cfg=self.cfg
        if self.new_day:
            prev=self.curve[-1]["nav"] if self.curve else self.start
            check(prev>0,"账户净值已耗尽，请另建账户")
            self.unit*=eq/prev
            self.high=max(self.high,self.unit)
            self.dd=min(self.dd,self.unit/self.high-1)
            flow=ZERO
        else:
            flow=self.curve.pop()["flow"]
        for r in items:
            if r["kind"]=="cash":
                delta=num(r.get("amount"),"出入金",-10**12)
                check(delta and self.cash+delta>=0 and eq+delta>0,"资金余额不足，现金流不能为零或提空账户")
                flow+=delta
                self.cash+=delta
                self.net_in+=delta
                eq+=delta
                self.action(r,delta)
        benchmark=None
        if cfg["benchmark"]:
            bar=self.bars.get(cfg["benchmark"],{})
            price=bar.get("c") if self.legacy or bar.get("close_flag",bar.get("flag"))!="halt" else None
            if len(self.curve)==0 and price:
                self.benchmark_base=price
            if price and self.benchmark_base:
                value=price*self.benchmark_units+self.benchmark_income
                if (not self.legacy and cfg["basis"]=="raw" and self.benchmark_last
                        and self.benchmark_checked!=self.day and not self.benchmark_block
                        and abs(value/self.benchmark_last-1)>=D("0.40")):
                    self.benchmark_block=self.day
                    self.note(cfg["benchmark"],"基准相邻有效估值变化达到 40%，需核实公司行动，暂不计算相对表现")
                self.benchmark_last=value
                if not self.benchmark_block:
                    benchmark=(value/self.benchmark_base-1)*100
        self.curve.append(dict(date=self.day,nav=eq,cash=self.cash,flow=flow,risk=risk,market_value=exposure,
                               risk_pct=risk/eq*100 if eq else None,unpaid=self.unpaid,
                               change=(self.unit-1)*100,drawdown=(self.unit/self.high-1)*100,benchmark=benchmark,
                               excess=(self.unit-1)*100-benchmark if benchmark is not None else None))

    def apply(self,d,items):
        market=self.m
        self.new_day=self.day!=d
        day=clock.paper._day(d)
        times=clock.session(market,day,self.calendars)
        check(times,d+" 休市或缺交易日历，请核对")
        check(times[1]<=self.stamp,d+" 当日日线尚不可用")
        intent=any(r["kind"] in ("buy","sell","seed","cash","cancel","stop") for r in items)
        if self.cfg["forward"] and intent:
            _,deadline=clock.next_day(market,day,self.calendars)
            check(deadline and self.stamp<deadline,d+" 无法核实下次开盘或已过前瞻登记时限，请用补录账户")
        if self.day and self.new_day:
            expected,_=clock.next_day(market,date.fromisoformat(self.day),self.calendars)
            check(expected and str(expected)==d,"不能跨过交易日。下一日应为 "+(str(expected) if expected else "待补表"))
        if self.new_day:
            self.bars={}
            self.unpriced.clear()
            self.previous_volume=self.volume
            self.volume={}
            self.deferred.clear()
        else:
            check(not any(r["kind"] in ("split","dividend","settle") for r in items),"公司行动须在推进当日时一并提交")
        self.day=d
        for r in items:
            if r["kind"]=="bar":
                s=r["symbol"]
                check(self.closing_status or "close_flag" not in r, "旧协议不包含收盘状态")
                if "basis" in r:
                    check(self.schema==SCHEMA and r["basis"]==self.cfg["basis"],s+" 行情复权口径与账户不一致")
                bar=parse_bar(r)
                check(s not in self.bars or self.bars[s]==bar,s+" "+d+" 已封存，不能修改日线")
                if not self.legacy and "volume" in r:
                    v=num(r["volume"],"成交量",0,10**18)
                    check(s not in self.bars or self.volume.get(s)==v,"成交量已封存，不能修改")
                    self.volume[s]=v
                self.bars[s]=bar
                if self.verified_close:
                    limits.complete_missed(self,s,bar)
        if self.new_day:
            self.opening=True
            self.process_open(items)
            self.opening=False
            if not self.legacy:
                limits.review_missed(self)
            for x in self.lots:
                x["age"]+=1
                bar=self.bars[x["symbol"]]
                if bar["flag"]=="halt":
                    self.stale.add(self.day)
                    self.note(x["symbol"],"停牌，沿用上次估值并标注，不能作为当日可成交价")
                else:
                    x["mark"]=bar["c"]
                    if halted(bar):
                        if self.schema == SCHEMA:
                            self.stale.add(self.day)
                        else:
                            self.prior_close_halts.add((x["symbol"], self.day))
        for r in items:
            if r["kind"]=="seed":
                check(not self.orders,"请在登记订单之前完整录入期初持仓")
                self.position(r,True)
        self.snapshot(items)
        self.close_orders(items)
        risk=self.values()[2]
        end=self.curve[-1]
        end.update(risk=risk,risk_pct=risk/end["nav"]*100 if end["nav"] else None)
        if risk>end["nav"]*self.cfg["risk"]/100:
            self.note("","风险超出预算，暂停新增风险。原持仓仍按防线复核")
        if not self.legacy:
            limits.daily(self)
        if intent or any(r["kind"]=="watch" for r in items):
            self.plan_days.add(self.day)

    def batch(self,raw,stamp,source):
        self.stamp=stamp
        check(isinstance(raw,list) and 0<len(raw)<=25000,"需要 1 至 25,000 条记录")
        days=defaultdict(list)
        linked=set()
        for r in raw:
            check(isinstance(r,dict) and r.get("kind") in TYPES, "操作类型无效")
            kind=r["kind"]
            check(set(r)<=COMMON|EXTRA.get(kind,set()),"存在与操作无关的字段，请检查 "+kind)
            if "link" in r:
                link=r["link"]["id"]
                check(link not in self.links and link not in linked,"判断已登记，不能重复使用")
                linked.add(link)
            if "note" in r:
                label(r["note"],"说明",512)
            if kind not in ("cash","tick"):
                r=dict(r,symbol=clock.symbol(self.m,r.get("symbol")))
            else:
                check("symbol" not in r,"出入金或空白日不填证券")
            days[str(clock.paper._day(r.get("date")))].append(r)
        for d in sorted(days):
            self.apply(d,days[d])
        if self.schema!=SCHEMA:
            self.legacy_batches+=1
        self.sealed.append(dict(recorded=stamp.isoformat(),source=source,rows=len(raw),first=min(days),
                                last=max(days),schema=self.schema))

    def report(self,now):
        end=self.curve[-1] if self.curve else None
        marks=[dict(x,gain=x["mark"]*x["qty"]-x["basis"],risk=self.risk(x)) for x in self.lots]
        next_day,deadline=None,None
        late=[]
        if self.day:
            next_day,deadline=clock.next_day(self.m,date.fromisoformat(self.day),self.calendars)
            probe=next_day
            while probe and clock.session(self.m,probe,self.calendars)[1]<=now:
                late.append(str(probe))
                probe,_=clock.next_day(self.m,probe,self.calendars)
        open_pnl=sum((x["gain"] for x in marks),ZERO)
        pnl=end["nav"]-self.net_in if end else ZERO
        residual=pnl-self.realized-open_pnl-self.dividends+self.opening_gain
        check(abs(residual)<=D("0.00000001"),"账户损益与持仓、现金、股息未平衡")
        closed=[x for x in self.fills if x["side"]!="buy"]
        volume=sum((x["qty"]*x["price"] for x in self.fills),ZERO)
        audit=dict(opening_gain=self.opening_gain,open_pnl=open_pnl,realized=self.realized,
                   dividends=self.dividends,residual=residual,closed=len(closed),volume=volume,
                   gains=sum(x["gain"]>0 for x in closed),losses=sum(x["gain"]<0 for x in closed))
        if not self.legacy:
            for x in marks:
                x["locked"]=limits.locked(self,x)
        return dict(controls=limits.summary(self),legacy=self.legacy,legacy_batches=self.legacy_batches,
                    config=self.cfg,currency=clock.CURRENCIES[self.m],day=self.day,audit=audit,
                    intervals=intervals(self.curve,self.fills,self.stale),
                    next=str(next_day) if next_day else None,deadline=deadline.isoformat() if deadline else None,
                    curve=self.curve,positions=marks,orders=self.orders,fills=self.fills,pending=list(self.pending),
                    received=self.dividends-self.unpaid,unpaid=self.unpaid,due=self.div_due,
                    cash=self.cash,nav=end["nav"] if end else self.cash,net_in=self.net_in,
                    pnl=pnl,realized=self.realized,notes=self.notes,
                    change=end["change"] if end else None,excess=end["excess"] if end else None,
                    dd=self.dd*100,fees=self.fees,slippage=self.slippage,actions=self.actions,
                    risk=end["risk"] if end else ZERO,late=late,plan_days=len(self.plan_days),
                    batches=self.sealed,verified_days=len(self.curve),assumed=sum(x["assumed"] for x in self.fills),
                    calendar_years=sorted(self.calendars),links=sorted(self.links))


def public(v):
    if isinstance(v,D):
        return float(v)
    if isinstance(v,dict):
        return {k:public(x) for k,x in v.items()}
    if isinstance(v,list):
        return [public(x) for x in v]
    return v
