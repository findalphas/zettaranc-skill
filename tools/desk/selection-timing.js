(() => {
  "use strict";
  const {api,h,btn,select,input,field,table,panel,tag,go,pct,fmt,row,div,stack,register}=Desk;
  const text=(...s)=>div("sub",...s), point=n=>n==null?"—":(n>0?"+":"")+fmt(n);
  const names={CN:"深市",SH:"沪市",US:"美国",TW:"台湾",HK:"香港",JP:"日本",KR:"韩国"};
  const labels={US:"采用拆股单位修正后的历史成分和滞后估值代理。2017 年没有新增可比估值。行业与财报有回填风险。",
    CN:"盈利、营收与利润同比、净资产收益率均为正。以披露和更新较晚日为准，次日才可使用。",
    SH:"同深市财务规则。业绩快报与定期报告分开按截止日取用。当前行业分类可能回填。",
    TW:"正市盈率不超过 25 且市净率除以市盈率至少 8%。这个比值只作代理，缺行业分类。"};
  const fold=(name,...body)=>h("details",{class:"lab-fold"},h("summary",null,name),stack(body));
  const save=(key,data)=>{
    const u=URL.createObjectURL(new Blob([data],{type:"application/json;charset=utf-8"}));
    h("a",{href:u,download:key+".json"}).click();
    setTimeout(()=>URL.revokeObjectURL(u),2000);
  };
  function coverage(c){
    const count=n=>fmt(n,0), g=c.groups;
    return stack(
      div("note caution","四地 "+c.parts+" 段中，A 至 D 四本账户同时有完整净值的只有 "+c.complete+
        " 段。严格四格匹配有 "+c.matched+" 组，分布在 "+c.matched_days+" 个市场日。请把整段净值与已计价窗口分开看。"),
      fold("有多少样本能比较？", text(count(c.candidates)+" 个候选证券日中，"+count(c.comparable)+
        " 个能判定筛选通过或未过。同股多日、窗口重叠，不能按独立交易计数。"),
        table(["规则","计价 / 到期","待核","有净值的时段"],Object.keys(g).map(k=>{
          const v=g[k];return [k,count(v.priced)+" / "+count(v.orders),v.pending,v.complete+" / "+c.parts];
        }))));
  }
  function diagnosis(p,count){
    const {reasons:r,risk:x,opportunities:o}=p.diagnostic,g=p.groups,c=p.calendar;
    const v=x.comparison;
    return stack(
      div("note","D 组的到期起点中，"+r.no_comparable+" 日没有可比对象，"+r.no_selection+" 日全未过筛，"+
        r.waiting+" 日有入选但在等 B1，"+r.submitted+" 日已发出订单。其中 "+g.D.pending+" 笔尚不能计价。"),
      table(["增量 · 点","共同起点","含无可比日","可比起点","仅有可比机会时"],Object.keys(o).map(k=>
        [count(k),p.differences[k].days,point(p.differences[k].mean),o[k].days,point(o[k].mean)])),
      text("共同起点只要求各组该日结果可算。有可比机会时还须 A 当天发出订单，保留通过筛选后等待的日期。"),
      fold("等初始权重和风险距离 · H 组对同业",
        text("同日、同行业、同波动档，按波动差最小匹配当日没有 B1 的可比股票。对照使用相同比例的防线和初始篮子权重。跳空、退出与复投让实际风险和持现产生差异。"),
        div("note",x.policy.orders+" 对已到期，H 另有 "+x.unmatched+" 笔无匹配。两边均可计价的起点 "+v.days+
          " 日，按日同仓超额差 "+point(v.mean)+" 个百分点。未匹配部分保留现金。"),
        table(["配对部分","计价 / 到期","净收益","同仓超额 · 点","平均持现","最大回撤","最差单笔路径"],
          [["H",x.policy],["同业",x.control]].map(([name,s])=>[name,s.priced+" / "+s.orders,pct(s.net),
            point(s.excess),pct(s.cash),pct(s.drawdown),pct(s.worst)])),
        text("样本不足或持现比例很高时，小回撤不能单独证明方法有效。没有交易的一侧不报告收益。")),
      text(c.source+" · 含预热 "+c.sessions+" 日，跳过迟到记录 "+c.late+" 条、表外记录 "+c.off_calendar+" 条。"));
  }
  function view(p,lbl){
    const {groups:g,differences:d,pairs:m,matched_interaction:w}=p;
    const keys=Object.keys(lbl), interaction=d.interaction;
    const valid=k=>(k==="interaction"?["A","B","C","D"]:k.split("-")).every(i=>g[i].priced>0);
    const cells=["A","B","C","D"].map(k=>{
      const x=g[k];
      return div("stat"+(k==="D"?" chosen":""),h("b",null,k+"　"+lbl[k]),
        div("figure216",x.priced?point(x.event):"—"),text("已计价 "+x.priced+" / "+x.orders+" 笔"),
        text(!x.orders?"无到期订单":x.pending?"待核 "+x.pending+" 笔，暂停组合统计":"同仓超额 "+point(x.excess)+" 点"));
    });
    const count=k=>k==="interaction"?"(D−B)−(C−A)":k.replace("-"," − ");
    const diff=keys=>table(["差值","日均增量","完整日","缺口日","正块 / 总块","最弱块","最强块"],
      keys.map(k=>{
        const v=d[k];
        return [count(k),valid(k)?point(v.mean):"缺交易",v.days,v.absent,valid(k)?v.positive+" / "+v.blocks:"—",
          valid(k)?point(v.low):"—",valid(k)?point(v.high):"—"];
      }));
    return stack(row(tag(p.market+" · "+p.benchmark,"info"),text(p.first+" 至 "+p.last+" · "+p.symbols+" 只 · "+p.sessions+
      " 个交易日 · 每边 "+p.cost+" 基点 · 卖出税 "+p.tax+" 基点")),
      text(p.source||labels[p.market]," 下列大数字是单笔相对同窗参照的平均超额，单位为百分点。"),
      ["CN","SH"].includes(p.market)&&p.first.startsWith("2025")?div("note caution","2025 年正规季报修订过晚，此处仅余少量快报。没有通过者时，不推断选股无效。"):null,
      text("通过选股 "+(p.reasons["筛选通过"]||0)+"，未通过 "+(p.reasons["筛选未过"]||0)+"，总计 "+p.candidates+" 个候选证券日。其余见候选去向。"),
      div("result216",cells),div("note",valid("interaction")&&interaction.days?
        "按有完整结果的共同起点计算，选股后加入 B1 的增量，减去未选股时加入 B1 的增量，平均为 "+
        point(interaction.mean)+" 个百分点。含无信号持现日。":"有分组缺少到期成交，暂不比较交互作用。"),
      diagnosis(p,count),
      diff(["B-A","C-A","D-B","D-C","interaction"]),
      text("同日先算每个等权篮子相对同仓参照的超额，再做差。每连续 21 个起点一块，尾块可较短。重叠窗口并不独立。"),
      fold("严格配对与分层 · 匹配不到也保留数量",
        text("同日、同行业、同过去 20 日波动档。D 组对照基本面未过且无 B1 的股票。"),
        div("note",m.priced+" 笔可配对，"+m.no_match+" 笔无匹配，"+m.missing+" 笔缺计价。按日均差 "+point(m.mean)+" 个百分点。"),
        text("选股通过或未过、B1 有或无，四格齐备且互斥的同日分组 "+w.cells+" 个，计价不全 "+w.incomplete+
          " 个，覆盖 "+w.days+" 日，交互增量 "+point(w.mean)+" 个百分点。"),
        table(["D 组分层","到期","计价","单笔平均超额","最差超额"],Object.entries(p.strata).map(([k,v])=>[k,v.count,v.priced,point(v.mean),point(v.worst)]))),
      fold("逐日账户、尾部损失和持现代价",
        text("初始分成 21 份，次日开盘进入，持有 20 个交易间隔。净值含现金，同仓参照用相同起止和占用仓位。缺口或无交易不报告完整账户。"),
        table(["组别","净收益","同仓参照","超额 · 点","最大回撤","平均持现","双边周转倍数","最差单笔路径","无单日","空仓错过上涨"],
          keys.map(k=>{const x=g[k];return [k,pct(x.net),pct(x.reference),point(x.excess),pct(x.drawdown),pct(x.cash),
            fmt(x.turnover),pct(x.worst),x.no_order,x.missed]}))),
      fold("买点、防线、仓位与成本压力",
        text("阈值 10、13、16 分别重新生成信号。压力栏对标的与基准各增加单边 20 基点，500 基点以上不再试算。"),
        table(["规则","已计价","待核","未到期","单笔平均超额","中位超额","加费后组合净收益"],
          keys.map(k=>{const x=g[k];return [k+"　"+lbl[k],x.priced,x.pending,x.reasons.young||0,point(x.event),point(x.event_median),pct(p.pressure?.[k]?.net)]})),
        diff(["E-D","F-E","G-F","H-G","I-D","J-D","C-K","L-D","M-D"])),
      fold("候选去向与拒绝原因 · "+p.candidates+" 个证券日",
        table(["候选状态","数量"],Object.entries(p.reasons)),
        table(["组别","开盘或停牌受阻","状态不全","退市","价格缺口","参照不全"],keys.map(k=>{
          const r=g[k].reasons;return [k,r.blocked||0,r.unknown||0,r.delist||0,r.gap||0,r.benchmark||0]})),
        text("事前篮子指纹 "+p.selection),text(p.strict?"严格检查双边开盘状态。":"日线无状态时仅作可交易假设。公司行动、价差和结算规则仍可能改变结果。")));
  }
  function experiment(ctx,lbl){
    const csv=()=>input("",{type:"file",accept:".csv"}),prices=csv(),pool=csv(),calendar=csv(),out=stack();
    const date=()=>input("",{type:"date"}),start=date(),end=date(),source=input("",{placeholder:"数据商和可见时间依据"}),
      basis=select([["split","拆股调整"],["total","总回报"],["raw","原始价"],["qfq","前复权"]]),
      cost=input("10",{type:"number",min:0,max:500}),tax=input("0",{type:"number",min:0,max:500}),
      strict=input("",{type:"checkbox"});
    async function run(){
      out.replaceChildren();
      const body={cost:cost.value,tax:tax.value,strict:strict.checked};
      if(!ctx.demo){
        for(const [k,f] of Object.entries({prices,pool})){
          if(!f.files[0]||f.files[0].size>6000000)throw Error("请选择两份各不超过 6 MB 的 CSV。");
          body[k]=await f.files[0].text();
        }
        if(calendar.files[0]){
          if(calendar.files[0].size>2000000)throw Error("年表文件过大。请只补缺少的年份。");
          body.calendar=await calendar.files[0].text();
        }
        Object.assign(body,{start:start.value,end:end.value,basis:basis.value,source:source.value});
      }
      const {result,document}=await api("factor216.run",body);
      out.replaceChildren(view(result,lbl),row(btn("导出实验 JSON",()=>save("selection-experiment",document))));
    }
    return panel(ctx.demo?"动手验证 · 教学数据":"用自己的候选名单重算",stack(
      row(h("a",{href:"/examples/backtest/prices.csv",download:"prices.csv"},"教学日线 CSV"),
        h("a",{href:"/examples/backtest/pool.csv",download:"pool.csv"},"教学名单 CSV"),
        text("教学区间 2024-05-06 至 2025-07-11，原始价。")),
      ctx.demo?text("演练复用虚构股票池。改动成本或要求交易状态，再观察结果。个人模式可导入两份 CSV。"):
        stack(text("使用九组历史实验的日线和名单格式。单一市场、统一价格口径，市场日历须连续。保留起点前至少 90 日。"),
          fold("查看 CSV 表头",text("日线　symbol,date,open,high,low,close,volume,status,known_on"),
            text("缺少交易日历时可补全年 CSV。表头 date,open,available,source。每日一行，交易日填带时区的开盘与数据可用时刻，休市两项留空。每行填公开 HTTPS 来源，不能覆盖已有年份。"),
            text("名单　id,symbol,benchmark,sector,since,known_on,decision,quality,leader,fair_value,source"),
            text("quality 和 leader 取 1 或 0，fair_value 与收盘价同口径。known_on 为首次可见日。行业栏为同市场行业参照代码。")),
          div("lab-grid",field("日线文件",prices),field("历史名单",pool),field("交易年表 · 仅补缺",calendar),field("来源",source),field("价格口径",basis),field("从",start),field("至",end))),
      div("lab-grid",field("单边成本 · 基点",cost),field("卖出税 · 基点",tax),field("开盘状态须齐备",strict)),
      row(btn(ctx.demo?"重算教学样本":"运行四组实验",run,"primary")),out));
  }
  register("factor216",async ctx=>{
    const {archive,exchange,labels:l}=await api("factor216.info");
    const a=JSON.parse(archive),e=JSON.parse(exchange),review=a.review,tot=review.total,out=stack();
    const market=select(["US","CN","SH","TW"].map(k=>[k,names[k]]),"US"),period=select([["1","后段"],["0","前段"]],"1");
    function show(){out.replaceChildren(view(a.experiments[market.value].parts[+period.value],l))}
    market.onchange=period.onchange=show;show();
    const data=Object.entries(e.markets).flatMap(([m,item])=>["early","late"].map(t=>{
      const s=item.periods[t];
      return [names[m]+" · "+(t==="late"?"2026 前九月":"2025"),s.priced,s.paired,s.screen_count,pct(s.ordinary_net),pct(s.fee_net),
        pct(s.dividend_net),point(s.excess),point(s.after_screen),point(s.expanded_price_excess)];
    }));
    return div("lab stack",panel("选股之后，再等 B1 有帮助吗？",stack(
      text("A 只要求资料可比，B 增加选股，C 只等 B1，D 两项都要求。每个市场采用当地可核实的条件，不能把各地数字合成一条收益曲线。"),
      coverage(a.coverage),
      row(field("市场样本",market),field("观察区间",period),tag("历史重建 · 非实盘","warn"),
        btn("导出四地结果",()=>save("selection-timing",archive))),out)),
      experiment(ctx,l),
      panel("美国 · 修正每股收益与股价单位",stack(
        text("保留原始面板。按期末至名单日的股数单位重新折算。资料不足时不估值。独立 B1 对照 U 两段结果完全一致。"),
        table(["区段","D 原到期","D 修正后","原同仓超额 · 点","修正后 · 点","可比交互增量 · 点"],
          a.experiments.US.parts.map((x,i)=>{const y=a.us_previous.parts[i];
            return [x.first+" 至 "+x.last,y.groups.D.orders,x.groups.D.orders,point(y.groups.D.excess),point(x.groups.D.excess),point(x.differences.interaction.mean)]})),
        text("修正 "+a.us_units.counts.corrected+" 条，缺价格 "+a.us_units.counts.missing+" 条，跨单位未能确认 "+a.us_units.counts.unconfirmed+" 条。"))),
      panel("同日低 J 的互斥对照",stack(
        text("独立复核原七组固定样本。只取 2026 年前九个月两边都出现且全部可计价的市场日。把 B1 从其余低 J 中剔除，先按日等权。"),
        div("note caution",tot.days+" 个市场日中，B1 在 "+tot.wins+" 日占优。平均相差 "+point(tot.mean)+" 个百分点。事后完整性筛选只适合诊断。"),
        fold("查看地区差异",table(["样本","市场日","B1 数","其余低 J","占优日","平均差 · 点","中位差 · 点"],
          Object.entries(review.markets).map(([m,s])=>[names[m],s.days,s.signals,s.others,s.wins,point(s.mean),point(s.median)]))))),
      panel("香港、日本与韩国 · 公司行动和执行成本",stack(
        text("沿用原 B1 窗口。含息结果只针对配对成功部分，交叉证据按当地可用来源筛查。旧口径扩展单列退市补证。"),
        table(["市场","原可计价","含息配对","交叉支持","原费用","当地费用","加入股息","含息超额 · 点","筛查后 · 点","旧口径扩展 · 点"],data),
        text("日线和月表不能核实每笔实际成交。详细证据与各市场缺口见三地复核说明。"),
        row(btn("导出三地复核",()=>save("exchange-checks",exchange))))),
      panel("继续核对",row(btn("全球历史验证",()=>go("universe215")),btn("九组实验",()=>go("lab",{tab:"history"})),
        btn("独立盲测",()=>go("blind216")),btn("连续前瞻观察",()=>go("prospect216")))));
  });
})();
