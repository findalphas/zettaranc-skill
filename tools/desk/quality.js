(() => {
  "use strict";
  const {register,api,h,btn,field,select,input,table,panel,tag,toast,confirm,icon,
         row,div,stack,plain,switchMode,replayTime,replayInput} = window.Desk;
  const kinds = {identity:"证券身份",bar:"行情",action:"公司行动",financial:"财务指标",
    statement:"财报整表",estimate:"年度预测",supply:"供需月报",commitment:"合约与融资",
    event:"事件披露",expectation:"市场预期",universe:"市场样本池",tape:"资金与筹码",
    macro:"宏观指标",exposure:"风格与行业暴露",account:"组合账单",
    monitor:"监测计划",observation:"信号登记",trackbar:"监测行情",
    calendar:"日历",holding:"成分",flow:"申赎"};
  const status = {trading:"交易",suspended:"停牌",missing:"缺失"};
  const sub = (...args) => div("sub",...args);
  const strong = value => h("strong",null,value);
  const date = value => plain(value || "—","nowrap");
  const number = x => x == null ? "—" : x.toLocaleString("zh-CN",{maximumSignificantDigits:15});
  const share = x => x == null ? "—" : number(x*100)+"%";
  const digest = hash => hash ? h("code",{title:hash},hash.slice(0,12)) : "—";
  const values = counts => Object.keys(kinds).filter(k=>counts[k])
    .map(k=>tag(kinds[k]+" "+counts[k]));
  const details = (label,...nodes) => h("details",{class:"dq-detail"},h("summary",null,label),stack(nodes));
  const bj = new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",
    day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
  const time = iso => iso ? bj.format(new Date(iso)) : "未记录";
  const visible = (res,kind) => res.records.filter(r=>r.kind===kind).sort((a,b)=>b.date.localeCompare(a.date));
  const point = record => div("dq-time",time(record.known));
  const state = r => r.state==="delisted" ? tag("已退市","bad") : tag("已上市","good");
  const changed = r => tag("第 "+r.version+" 版",r.version>1 ? "info" : "");
  const event = r => r.action==="split" ? "拆并股" : "分红";
  const dayEnd = day => day+"T23:59:59";
  const local = value => (value.length===16 ? value+":00" : value)+"+08:00";

  function listing(labels,rows,format,fallback="该截点暂无可见记录") {
    if(!rows.length) return div("dq-none",fallback);
    const outer = div("stack"), limit=15;
    function page(offset) {
      const slice=rows.slice(offset,offset+limit);
      const content=table(labels,slice.map(format));
      content.setAttribute("tabindex","0");
      content.setAttribute("aria-label",labels.join("、"));
      const prev=btn("上一页",()=>page(offset-limit),"small");
      const next=btn("下一页",()=>page(offset+limit),"small");
      prev.disabled=offset===0;
      next.disabled=offset+limit>=rows.length;
      outer.replaceChildren(content);
      if(rows.length>limit) outer.append(div("row end",prev,
        sub((offset+1)+"–"+(offset+slice.length)+" / "+rows.length),next));
    }
    page(0);
    return outer;
  }

  function warnings(issues,label="待核事项") {
    if(!issues.length) return null;
    return div("note caution",h("details", {open:issues.length<=3},
      h("summary",null,label+" · "+issues.length),
      h("ul",null,issues.map(msg=>h("li",null,msg)))));
  }

  function identityPage(res) {
    const ids=visible(res,"identity"), days=visible(res,"calendar");
    return stack(
      panel("身份沿革",listing(["生效日","代码 / 名称","市场","币种","别名","状态","可用时刻"],ids,
        r=>[date(r.date),[strong(r.symbol),sub(r.name)],r.market,r.currency,r.aliases?.join("、")||"—",state(r),point(r)]),
        tag("稳定编号 "+res.identity.id,"info")),
      panel("交易日历",listing(["日期","市场","交易状态","开盘 / 收盘 · 当地","时区","可用时刻","来源与说明"],days,
        r=>[date(r.date),r.market,r.open ? tag("开市","good") : tag("休市"),
          r.open?(r.start||"—")+" / "+r.close:"—",
          r.timezone,point(r),[r.source,sub(r.reason)]],"缺少该市场的日历，无法确认交易状态"),
        sub("仅列出资料中已登记的交易日与休市日")));
  }

  const financialFields = {revenue:"收入",net_income:"归母净利润",equity:"归母普通股净资产",
    cfo:"经营现金流",capex:"资本开支",ebitda:"EBITDA",cash:"现金",debt:"有息债务",
    minority:"少数股东权益",preferred:"优先股",shares:"期末普通股数",fcff:"企业自由现金流"};
  const basis = r=>r.standard+" · "+(r.scope==="consolidated"?"合并":"单体");
  const unit = r=>r.currency+" × "+number(r.unit);
  function financeDetails(r) {
    return details((r.period||"预测 FY")+" "+r.date,sub(unit(r)," · ",basis(r)),
      ...Object.entries(financialFields).filter(([key])=>key in r).map(([key,label])=>
        div("row between",label,strong(number(r[key])))));
  }

  function statements(res,kind) {
    const rows=visible(res,kind), forecast=kind==="estimate";
    if(!rows.length) return null;
    return panel(kinds[kind],listing([forecast?"目标期末":"报告期末","收入","归母净利润","FCFF",
      "币种 / 倍数","版本","本版可用","来源与说明"],rows,r=>[
        financeDetails(r),number(r.revenue),number(r.net_income),number(r.fcff),
        [unit(r),sub(basis(r))],changed(r),point(r),[r.source,sub(r.reason)]]),
      sub(forecast?"按已公开的版本查看未来目标期。预测值与实际财报分列。":"展开报告期查全部原值。金额和股数共用倍数。"));
  }

  function prices(res) {
    const bars=visible(res,"bar"), actions=visible(res,"action"), reports=visible(res,"financial");
    return stack(
      panel("原始价与复权价",listing(["交易日","状态","原始收盘","复权收盘","开盘 / 最高 / 最低","成交量","可用时刻","说明"],bars,
        r=>[date(r.date),tag(status[r.status],r.status==="trading"?"good":"warn"),number(r.close),
          number(r.adjusted),[r.open,r.high,r.low].map(number).join(" / "),number(r.volume),point(r),r.reason||"—"],
        "该证券在截点内没有日线，不能推定为停牌或沿用前一日收盘价"),sub("各期价格按来源所列口径展示")),
      panel("公司行动",listing(["生效日","事件","数值","可用时刻","来源","说明"],actions,
        r=>[date(r.date),event(r),number(r.value),point(r),r.source,r.reason||"—"])),
      statements(res,"statement"),statements(res,"estimate"),
      panel("财务披露",listing(["报告期","指标","数值","币种","版本","首次可用","本版可用","说明"],reports,
        r=>[date(r.date),r.metric,number(r.value),r.currency||"—",changed(r),time(r.first_known),point(r),r.reason||"—"]),
        sub("只列截至所选时刻已可用的版本，可在「修订与来源」查看历史值")));
  }

  function fund(res,jump) {
    const holdings=visible(res,"holding"), flow=visible(res,"flow"), exposure=res.exposure;
    const names=new Map(res.instruments.map(r=>[r.id,r]));
    const weights=Object.entries(exposure?.weights||{}).map(([id,weight])=>({id,weight}));
    function composition(members) {
      return listing(["成分 / 编号","占基金权重"],[...members].sort((a,b)=>b.weight-a.weight),m=>{
        const id=names.get(m.id);
        const label=id ? [btn(id.symbol,()=>jump(m.id),"text"),sub(id.name+" · "+m.id)] : [strong(m.id),sub("身份待核")];
        return [label,div("dq-track",h("progress",{max:1,value:m.weight,"aria-label":m.id+" 权重"}),share(m.weight))];
      },"该截点未取得可核实的成分");
    }
    return stack(div("grid2",
      panel("直接成分",composition(holdings[0]?.members||[]),sub(holdings[0] ? "生效日 "+holdings[0].date : "尚无披露")),
      panel("穿透权重",stack(composition(weights),warnings(exposure?.issues||[])),
        exposure ? tag("未覆盖 "+share(exposure.uncovered),exposure.uncovered>0?"warn":"good") : tag("未计算","warn"))),
      panel("历次成分披露",listing(["生效日","成分数","可用时刻","版本","查看明细","来源与说明"],holdings,r=>[
        date(r.date),r.members?.length??"—",point(r),changed(r),
        details("成分与权重",...(r.members||[]).map(m=>div("row between",m.id,strong(share(m.weight))))),[r.source,sub(r.reason)]]),
        sub("历史列表保留当期编号和权重，修改上方日期可以重算当期穿透")),
      panel("申购与赎回",listing(["日期","申购","赎回","净流入","币种","可用时刻","来源与说明"],flow,r=>[
        date(r.date),number(r.subscription),number(r.redemption),
        number(r.subscription==null||r.redemption==null ? null : r.subscription-r.redemption),
        r.currency,point(r),[r.source,sub(r.reason)]]),sub("净流入按同币种申购减赎回计算")));
  }

  const contracts={prepayment:"预付款",expansion:"客户出资扩产",contract:"长期合同",warrant:"认股权证",financing:"融资"};
  const progress={proposed:"拟议",signed:"已签署",paid:"已付款",cancelled:"已撤回",expired:"已到期"};
  function supplyDetails(r) {
    return details(r.product+" · "+r.spec,sub(r.currency+" / "+r.volume_unit),
      ...Object.entries({spot:"现货价",contract:"合约价",asp:"平均实现价",unit_cost:"单位成本",
        shipments:"出货量",inventory:"库存",capacity:"产能",capex:"资本开支"}).map(([key,label])=>
        div("row between",label,strong(number(r[key])))),
      sub("数量单位为 "+r.volume_unit+"，资本开支单位为 "+r.currency+"。"));
  }
  function terms(r) {
    return details([r.deal,contracts[r.instrument],progress[r.status]].join(" · "),
      strong(r.customer+" · "+r.product),
      sub("金额 "+number(r.amount)+" "+r.currency),
      sub("潜在新增股数 "+number(r.new_shares)),
      sub("行权价 "+number(r.strike)+" "+r.currency+" / 股"),
      div("",r.terms));
  }
  function industry(res) {
    const observations=visible(res,"supply"), deals=visible(res,"commitment");
    return stack(
      panel("供需月报",listing(["月末","产品与原值","币种 / 数量单位","实现价","出货量","版本","本版可用","来源与说明"],
        observations,r=>[date(r.date),supplyDetails(r),r.currency+" / "+r.volume_unit,number(r.asp),
          number(r.shipments),changed(r),point(r),[r.source,sub(r.reason)]]),
        sub("按供应商、产品和月末取当时可见的最新整表。展开查看现货、合约价、库存、产能、成本与资本开支。")),
      panel("合约与融资",listing(["生效日","交易与条款","客户或出资方","产品","版本","本版可用","来源与说明"],
        deals,r=>[date(r.date),terms(r),r.customer,r.product,changed(r),point(r),[r.source,sub(r.reason)]]),
        sub("按生效日列示历史状态。已签署与已支付可能属于同一笔，不能累加金额。横线表示未披露或不适用。")));
  }

  const roles={release:"正式首发",repost:"转载",revision:"修订",withdrawn:"撤回"};
  const categories={announcement:"公告",news:"新闻",earnings:"业绩",call:"电话会",
    policy:"政策",contract:"合同",financing:"再融资"};
  function disclosure(r) {
    return details([r.event,categories[r.category],roles[r.role]].join(" · "),
      strong(r.headline),div("",r.detail),sub(r.metric+" · "+number(r.actual)+" "+r.unit),
      sub("指标方向 "+({higher:"越高越好",lower:"越低越好",neutral:"中性"})[r.direction]),
      sub("关联编号 "+(r.related.join("、")||"—")));
  }
  function disclosures(res) {
    const all=[...res.history].reverse(), events=all.filter(r=>r.kind==="event");
    const forecasts=all.filter(r=>r.kind==="expectation");
    const first=events.filter(r=>r.role==="release").length;
    return stack(
      panel("披露与转载",listing(["当地日期","事件与内容","版本","本版可用 · 北京","采集 · 北京","来源与说明"],
        events,r=>[date(r.date),disclosure(r),changed(r),point(r),time(r.collected),[r.source,sub(r.reason)]]),
        sub("正式首发 "+first+" 项。转载保留来源，修订和撤回沿用原编号。")),
      panel("预期沿革",listing(["当地日期","事件 / 指标","预期值 / 单位","版本","本版可用 · 北京","来源与说明"],
        forecasts,r=>[date(r.date),[strong(r.event),sub(r.metric)],number(r.value)+" "+r.unit,
          changed(r),point(r),[r.source,sub(r.reason)]]),
        sub("此处列出全部可见版本。请到「事件与预期差」核查首发前的可比预期。")));
  }

  function members(r) {
    return details(r.members.length+" 个样本",
      listing(["证券编号","所属板块"],r.members,m=>[m.id,m.sector],"当前版本样本池为空"));
  }
  function tape(r) {
    return details("净流量 "+number(r.net_flow)+" "+r.currency,
      sub("当日成交额 "+number(r.turnover)+" "+r.currency),
      sub("筹码区间 · 原始价格 "+number(r.band_low)+" 至 "+number(r.band_high)),
      sub("股东户数 "+number(r.holders)),div("",r.method));
  }
  function structure(res) {
    const pools=visible(res,"universe"), trades=visible(res,"tape");
    if(pools.length) return panel("市场观察样本池",
      listing(["生效日","板块与样本","版本","本版可用 · 北京","来源与说明"],pools,
        r=>[date(r.date),members(r),changed(r),point(r),[r.source,sub(r.reason)]]),
      sub("样本池用于统计涨跌家数和板块强弱。基金实际持仓和权重另查「ETF 成分与申赎」。"));
    return panel("每日资金与筹码",
      listing(["交易日","样本净流量与口径","成交额","筹码原价下沿 / 上沿","股东户数","版本","本版可用 · 北京","来源与说明"],
        trades,r=>[date(r.date),tape(r),number(r.turnover)+" "+r.currency,
          number(r.band_low)+" / "+number(r.band_high),number(r.holders),changed(r),point(r),[r.source,sub(r.reason)]]),
      sub("筹码区间按原始股价记录，不能填入历史复盘 CSV 中的价区持仓占比。横线表示资料缺失。"));
  }
  const releases={first:"首发",revision:"修订",withdrawn:"撤回"};
  const metrics={rate:"利率",fx:"汇率",credit:"信用",liquidity:"流动性",risk:"风险偏好"};
  function mapping(r) {
    return details(r.members.length+" 项暴露",r.members.map(m=>div("",
      strong([m.market,m.style,m.sector].join(" · ")),div("",m.thesis),
      sub(Object.entries(metrics).map(([k,v])=>v+" "+(m.weights[k]>0?"+1":m.weights[k])).join(" ／ ")))));
  }
  function macro(res) {
    return stack(panel("宏观观测值",listing(["观测日","维度 / 指标","数值","偏支持方向","有效天数","披露","本版可用 · 北京","来源与说明"],
      visible(res,"macro"),r=>[date(r.date),[metrics[r.metric],sub(r.name)],number(r.value)+" "+r.unit,
        r.direction===1?"指标上升":"指标下降",r.max_age,releases[r.release],point(r),[r.source,sub(r.reason)]]),
      sub("查看当时的最新值。首次公布值和各次修订可在「修订与来源」逐条核对。")),
    panel("跨市场风格与行业",listing(["生效日","假设与权重方向","版本","本版可用 · 北京","来源与说明"],
      visible(res,"exposure"),r=>[date(r.date),mapping(r),changed(r),point(r),[r.source,sub(r.reason)]]),
      sub("展开查看各维度方向。+1 为同向，-1 为反向，0 表示不纳入该项。")));
  }
  function ledger(r) {
    return details(r.events.length+" 笔流水 · "+r.base,
      sub("上一期 ",r.previous||"期初"," · ",r.statement?"有对账单":"未附对账单"),
      h("pre",{class:"prose"},JSON.stringify({events:r.events,prices:r.prices,fx:r.fx,
        statement:r.statement,limits:r.limits,scenarios:r.scenarios},null,2)));
  }
  function accounts(res) {
    return panel("组合账单与期末估值",listing(["估值日","账单与流水","基准与点位","汇率","版本","本版可用 · 北京","来源与说明"],
      visible(res,"account"),r=>[date(r.date),ledger(r),[r.benchmark_name,sub(r.benchmark??"—")],
        Object.entries(r.fx).map(([ccy,rate])=>div("",ccy+" "+(rate??"—"))),changed(r),point(r),[r.source,sub(r.reason)]]),
      sub("展开查看当期成交、价格、对账单与情景假设。到「组合风险与归因」选择同一组合和批次复算。"));
  }
  function monitoring(res) {
    return stack(
      panel("监测计划",listing(["冻结日","样本外区间","近期起点","规则与基准","可用时刻","来源"],
        visible(res,"monitor"),r=>[date(r.date),summary(r),date(r.split),
          [Object.keys(r.rules).join("、"),sub(Object.values(r.benchmarks).join("、"))],point(r),r.source]),
        sub("在「策略持续监测」填写同一计划编号并选择本批数据，查看各期限的触发和未触发对照。")),
      panel("信号登记",listing(["交易日","标的","规则","环境","当日判断","可用时刻","来源与说明"],
        visible(res,"observation"),r=>[date(r.date),r.symbol,r.rule,r.environment,
          r.triggered?tag("触发","info"):tag("未触发"),point(r),[r.source,sub(r.reason)]]),
        sub("缺少登记的观察点单独列入监测报告。")),
      panel("标的与基准行情",listing(["交易日","代码","开盘 / 最高 / 最低 / 收盘","版本","可用时刻","来源与说明"],
        visible(res,"trackbar"),r=>[date(r.date),r.symbol,[r.open,r.high,r.low,r.close].map(number).join(" / "),
          changed(r),point(r),[r.source,sub(r.reason)]])));
  }
  function summary(r) {
    switch(r.kind) {
      case "monitor": return details(r.start+" 至 "+r.end,h("pre",{class:"prose"},JSON.stringify(r,null,2)));
      case "observation": return [r.symbol,r.rule,r.environment,r.triggered?"触发":"未触发"].join(" · ");
      case "trackbar": return [r.symbol,[r.open,r.high,r.low,r.close].map(number).join(" / ")].join(" · ");
      case "account": return ledger(r);
      case "macro": return [metrics[r.metric],r.name,releases[r.release],number(r.value)+" "+r.unit].join(" · ");
      case "exposure": return mapping(r);
      case "identity": return [r.symbol,r.name,r.state==="delisted"?"退市":"上市"].join(" · ");
      case "action": return event(r)+" "+number(r.value);
      case "bar": return [status[r.status],"原始 "+number(r.close),"复权 "+number(r.adjusted)].join(" · ");
      case "financial": return r.metric+" "+number(r.value)+" "+(r.currency||"");
      case "statement":
      case "estimate": return financeDetails(r);
      case "supply": return supplyDetails(r);
      case "commitment": return terms(r);
      case "event": return disclosure(r);
      case "universe": return members(r);
      case "tape": return tape(r);
      case "expectation": return [r.event,r.metric,number(r.value)+" "+r.unit].join(" · ");
      case "holding": return r.members ? details(r.members.length+" 项成分",
        ...r.members.map(m=>div("row between",m.id,share(m.weight)))) : "缺少成分";
      case "flow": return "申购 "+number(r.subscription)+" / 赎回 "+number(r.redemption)+" "+r.currency;
      case "calendar": return r.open ? (r.start?"开盘 "+r.start+" · ":"")+"收盘 "+r.close+" "+r.timezone : "休市";
    }
  }

  function history(res) {
    const list=div("stack"), filter=select([["","全部类别"],...Object.entries(kinds)],"",{"aria-label":"筛选资料类别"});
    const items=[...res.history].sort((a,b)=>Date.parse(b.known)-Date.parse(a.known));
    function update() {
      const selected=items.filter(r=>!filter.value||filter.value===r.kind);
      list.replaceChildren(listing(["生效日 / 目标期末","类别 / 版本","当版内容","本版可用","来源与缺失说明","追溯"],selected,
        r=>[date(r.date),[kinds[r.kind],sub(changed(r))],summary(r),point(r),
          [r.source,r.reason?sub(r.reason):null],
          details("查看",sub("首次可用 "+time(r.first_known)),sub("上一版 "+time(r.previous_known)),
            sub("采集 "+time(r.collected)),sub("授权 "+(r.license||"未记录")),sub("SHA-256 ",r.sha256||"未记录"))]));
    }
    filter.onchange=update;
    update();
    return panel("全部可见版本",stack(
      sub("同一项按可用时间保留初版与后续修订。可用、采集及导入时刻均按北京时间显示。"),
      list,sub("截面指纹 ",res.fingerprint||"—"),sub("整批数据指纹 ",res.revision||"—")),filter);
  }

  function overview(res,strict,jump) {
    const r=res.identity;
    if(!r&&!res.panel&&!res.account&&!res.monitor) return warnings(res.issues)||div("note caution","当前截点没有可查的证券、面板、组合或监测计划。请核对生效日、可用时刻及采集记录。");
    const content=div("stack"), tabs=div("tabs");
    const pages=[];
    if(res.records.some(x=>x.kind==="universe"||x.kind==="tape")) pages.push(["市场结构资料",()=>structure(res)]);
    if(r?.asset==="etf") pages.push(["ETF 成分与申赎",()=>fund(res,jump)]);
    if(res.records.some(x=>x.kind==="supply"||x.kind==="commitment")) pages.push(["产业资料",()=>industry(res)]);
    if(res.records.some(x=>x.kind==="event"||x.kind==="expectation")) pages.push(["事件资料",()=>disclosures(res)]);
    if(res.monitor) pages.push(["监测资料",()=>monitoring(res)]);
    else if(res.account) pages.push(["组合账单",()=>accounts(res)]);
    else if(res.panel) pages.push(["宏观资料",()=>macro(res)]);
    else pages.push(["行情与财务",()=>prices(res)],["身份与日历",()=>identityPage(res)]);
    pages.push(["修订与来源",()=>history(res)]);
    const controls=pages.map(([label,render],i)=>btn(label,()=>{
      controls.forEach((b,n)=>{b.classList.toggle("active",n===i);b.setAttribute("aria-pressed",String(n===i))});
      content.replaceChildren(render());
    }));
    tabs.append(...controls);
    controls[0].click();
    const aliases=r?.aliases?.length ? " · 别名 "+r.aliases.join("、") : "";
    return stack(div("dq-overview",
      (res.monitor||res.account||res.panel)?div("dq-identity",row(h("h2",null,res.monitor||res.account||res.panel),
        tag(res.monitor?"监测计划":res.account?"组合账单":"宏观面板","info"))):div("dq-identity",
        row(h("h2",null,r.symbol),strong(r.name),tag(r.asset==="etf"?"ETF":"股票","info"),state(r)),
        sub([r.id,r.market,r.currency].join(" · ")+aliases)),
      div("dq-facts",
        div("",sub("生效日截止"),strong(res.day)),
        div("",sub(strict?"采集与可用截止 · 北京":"可用截止 · 北京"),strong(time(res.at))),
        div("",sub("当期记录"),strong(res.records.length)),
        div("",sub("历史修订"),strong(res.history.filter(row=>row.version>1).length)))),
      warnings(res.issues||[],"截点内全库待核事项"),tabs,content);
  }

  function upload(reload) {
    const file=input("",{type:"file",accept:".json,application/json","aria-label":"选择数据质量 JSON"}),
      preview=div("stack");
    file.onchange=()=>preview.replaceChildren();
    const check=btn("预览差异",async()=>{
      preview.replaceChildren();
      const selected=file.files[0];
      if(!selected) return toast("请先选择 JSON 文件");
      if(selected.size>2*1024*1024) return toast("文件超过 2 MiB，请检查数据范围","error");
      let dataset_text;
      try {dataset_text=new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer())}
      catch {return toast("无法读取文件，请使用 UTF-8 编码的 JSON","error")}
      if(selected!==file.files[0]||!file.isConnected) return;
      const result=await api("quality.preview",{dataset_text});
      if(selected!==file.files[0]||!file.isConnected) return;
      const save=btn("确认保存",async()=>{
        if(!await confirm("保存数据版本","将本批 "+result.count+" 条记录保存到本机，加入 "+result.added+
          " 条，移出 "+result.removed+" 条。仍可回看之前保存的版本。","保存版本")) return;
        if(selected!==file.files[0]||!save.isConnected) return toast("所选文件有变化，请重新预览","warn");
        const saved=await api("quality.save",{dataset_text,token:result.token,confirmed:true});
        if(!save.isConnected) return;
        preview.replaceChildren();
        toast("已保存 "+saved.count+" 条记录");
        await reload({revision:saved.revision});
      },"primary");
      preview.replaceChildren(row(strong("本批 "+result.count+" 条"),tag("加入 "+result.added,"info"),
        tag("移出 "+result.removed,result.removed?"warn":""),values(result.counts)),
        warnings(result.issues||[])||sub("校验已通过，请核对更新范围。"),
        result.added||result.removed ? row(save,sub("确认后才写入本机。")) : sub("与最新入库内容相同，无需重复保存。"));
    });
    return stack(row(file,check),sub("请上传完整的 UTF-8 JSON，最多 5,000 条、2 MiB。避免写入账户、密钥和私人信息。"),preview);
  }

  register("quality",async ctx=>{
    const root=div("quality stack");
    let epoch=0;
    async function reload(params) {
      const seq=++epoch;
      const data=await api("quality.view",params);
      if(seq!==epoch) return;
      const strict=params.strict===true;
      const versions=data.revisions;
      const q=input(data.q||"",{list:"dq-names",placeholder:"代码、名称、别名或编号",maxLength:100,autocomplete:"off"});
      const names=h("datalist",{id:"dq-names"},data.instruments.map(i=>h("option",{value:i.id},i.symbol+" · "+i.name)),
        (data.panels||[]).map(id=>h("option",{value:id},"宏观面板")),
        (data.monitors||[]).map(id=>h("option",{value:id},"监测计划")),
        (data.accounts||[]).map(id=>h("option",{value:id},"组合账单")));
      const day=input(data.day,{type:"date",required:true});
      const at=input(time(data.at).replace(" ","T"),{type:"datetime-local",step:1,required:true});
      const collected=input("",{type:"checkbox",checked:strict});
      const active=()=>({day:day.value,at:local(at.value),q:q.value.trim(),revision:data.revision,
        vintage:params.vintage,strict:collected.checked});
      const dirty=sub("条件已修改，点击「重算截面」后更新结果。");
      dirty.hidden=true;
      let linked=at.value===dayEnd(day.value);
      day.oninput=()=>{if(linked&&day.value) at.value=dayEnd(day.value)};
      at.oninput=()=>{linked=at.value===dayEnd(day.value)};
      for(const control of [day,at,q,collected]) control.addEventListener("input",()=>{dirty.hidden=false;epoch++});
      const query=btn("重算截面",()=>{
        if(day.reportValidity()&&at.reportValidity()) return reload(active());
      },"primary");
      q.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing) query.click()};
      const presets=ctx.demo ? row(...[
        ["调仓前","CHIP.US","2026-06-10"],["调仓后","CHIP.US","2026-06-12"],["个股修订","MEM.US","2026-06-12"]
      ].map(([label,code,value])=>btn(label,()=>reload({q:code,day:value,at:dayEnd(value)+"+08:00",strict}),"small"))) : null;
      const header=panel("按历史截点核对",stack(
        div("dq-query",field("证券、面板、组合或计划编号",q),field("生效日截止",day),field("可用截止 · 北京时间",at),query),
        names,
        div("row between",h("label",{class:"row muted"},collected,"严格模式 · 只查当时已采集的资料"),presets),
        dirty),ctx.demo ? tag("模拟样例 · 非真实行情","info") : row(tag("本机版本"),digest(data.revision)));
      const pointInTime={day:data.day,at:data.at,strict};
      const show=()=>overview(data,strict,uid=>reload({...pointInTime,q:uid,revision:data.revision,vintage:params.vintage}));
      const vintage=replayInput("本机入库截止 · 北京时间",params.vintage);
      const historyTools=div("row dq-vintage",vintage.fields,
        btn("查入库版本",()=>{
          const cutoff=vintage.read();
          if(cutoff)return reload({...pointInTime,vintage:cutoff});
        }),
        btn("返回最新版",()=>reload(pointInTime)));
      const transfer=panel(ctx.demo ? "模拟数据模板" : "导入与版本",
        ctx.demo ? row(sub("模拟数据仅供练习，切换至个人研究可导入自己的数据。"),
          btn("切换到个人研究",()=>switchMode(false),"small")) :
          stack(!params.vintage ? upload(reload) : sub("限定入库时间后只回看历史版本。返回最新版后可继续导入。"),
            historyTools,sub("按导入时刻回看会排除之后的版本。小数秒留空表示整秒。"),
            versions.length ? listing(["导入时刻 · 北京","版本指纹","记录数","操作"],versions,
            v=>[replayTime(v.imported),digest(v.revision),v.count,row(v.revision===data.revision ? tag("查看中","good") :
              btn("查看此版",()=>reload({...pointInTime,revision:v.revision,vintage:params.vintage}),"small"),
              btn("按此时刻回看",()=>reload({...pointInTime,revision:v.revision,vintage:v.imported}),"small"))]) :
            warnings(data.issues)),
        [h("a",{href:"/zettaranc-research/data/quality-demo.json",download:"quality-demo.json"},
          icon("down",15)," 下载模拟 JSON 模板"),
         h("a",{href:"/zettaranc-research/data/valuation-demo.json",download:"valuation-demo.json"},
          icon("down",15)," 下载财报与预测模板"),
         h("a",{href:"/zettaranc-research/data/supply-demo.json",download:"supply-demo.json"},
          icon("down",15)," 下载产业链与供需模板"),
         h("a",{href:"/zettaranc-research/data/events-demo.json",download:"events-demo.json"},
          icon("down",15)," 下载事件与预期差模板"),
         h("a",{href:"/zettaranc-research/data/structure-demo.json",download:"structure-demo.json"},
          icon("down",15)," 下载市场结构与资金行为模板"),
         h("a",{href:"/zettaranc-research/data/macro-demo.json",download:"macro-demo.json"},
          icon("down",15)," 下载宏观与市场状态模板"),
         h("a",{href:"/zettaranc-research/data/allocation-demo.json",download:"allocation-demo.json"},
          icon("down",15)," 下载组合风险与归因模板"),
         h("a",{href:"/zettaranc-research/data/monitor-demo.json",download:"monitor-demo.json"},
          icon("down",15)," 下载策略持续监测模板"),
         h("a",{href:"/zettaranc-research/data/compare-demo.json",download:"compare-demo.json"},
          icon("down",15)," 下载多策略比较模板")]);
      const screens=ctx.demo||versions.length ? [header,show(),transfer] : [transfer];
      root.replaceChildren(...screens);
    }
    await reload(ctx.demo ? {q:"CHIP.US"} : {});
    return root;
  });
})();
