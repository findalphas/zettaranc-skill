(() => {
  "use strict";
  const {register,api,h,btn,field,select,input,table,panel,tag,icon,go,row,div,stack,plain,fmt}=window.Desk;

  const products=["DRAM","NAND","HBM"];
  const instruments={prepayment:"预付款",expansion:"出资扩产",contract:"长期合同",warrant:"认股权证",financing:"再融资"};
  const statuses={proposed:"拟议",signed:"已签约",paid:"已支付",cancelled:"已取消",expired:"已到期"};
  const sub=(...parts)=>div("sub",...parts);
  const bold=text=>h("strong",null,text);
  const details=(name,...body)=>h("details",null,h("summary",null,name),stack(body));
  const missing=text=>div("sp-empty",text);
  const short=hash=>hash?h("code",{title:hash},hash.slice(0,12)):"—";
  const template=()=>h("a",{href:"/zettaranc-research/data/supply-demo.json",download:"supply-demo.json"},icon("down",15)," 下载供需模板");
  const bj=new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",
    day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
  const time=value=>value?bj.format(new Date(value)):"未记录";
  const local=value=>(value.length===16?value+":00":value)+"+08:00";
  const finite=Number.isFinite;
  const num=n=>!finite(n)?"—":n&&(Math.abs(n)<.005||Math.abs(n)>=1e12)?n.toExponential(3):fmt(n);
  const pct=(n,signed=false)=>finite(n)?(signed&&n>0?"+":"")+num(n*100)+"%":"—";
  const million=n=>finite(n)?num(n/1e6):"—";
  const delta=n=>plain(pct(n,true),finite(n)&&n!==0?(n>0?"positive":"negative"):"muted");
  const metric=(label,value,note)=>div("sp-stat",sub(label),bold(value),note?sub(note):null);
  const items=lines=>h("ul",null,lines.map(t=>h("li",null,t)));

  function notes(head,lines) {
    const messages=[...new Set(lines.filter(Boolean))];
    return messages.length ? div("note caution",details(head+" · "+messages.length,items(messages))) : null;
  }

  function list(columns,data,render,empty="该截点暂无可见记录。") {
    if(!data.length) return missing(empty);
    const box=div("stack"), size=12;
    function page(start) {
      const end=Math.min(start+size,data.length);
      const t=table(columns,data.slice(start,end).map(render));
      t.tabIndex=0;
      t.setAttribute("aria-label",columns.join("、"));
      box.replaceChildren(t);
      if(size>=data.length) return;
      const prev=btn("上一页",()=>page(start-size),"small");
      const next=btn("下一页",()=>page(start+size),"small");
      prev.disabled=start===0;
      next.disabled=end===data.length;
      box.append(div("row end",prev,sub((start+1)+"–"+end+" / "+data.length),next));
    }
    page(0);
    return box;
  }

  function svg(name,attrs,label) {
    const n=document.createElementNS("http://www.w3.org/2000/svg",name);
    Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,v));
    if(label!=null) n.textContent=label;
    return n;
  }

  const colors=["#147969","#5877b0","#c98139","#785c95","#548c99","#9a7248"];
  function exposure(r,choose) {
    const ids=new Map(r.members.map(m=>[m.identity.id,m.identity.symbol]));
    const members=[...r.members].sort((a,b)=>b.weight-a.weight);
    const blocks=svg("svg",{viewBox:"0 0 1000 24",preserveAspectRatio:"none","aria-hidden":true});
    let x=0;
    for(const [i,m] of members.entries()) {
      const width=m.weight*1000;
      blocks.append(svg("rect",{x,width,height:24,fill:colors[i%colors.length]}));
      x+=width;
    }
    const weights=list(["成分","穿透权重",r.product+" 月报"],members,m=>{
      const p=m.products[r.product]?.latest;
      const dot=svg("svg",{width:9,height:9,"aria-hidden":true});
      dot.append(svg("circle",{cx:4.5,cy:4.5,r:4.5,fill:colors[members.indexOf(m)%colors.length]}));
      const open=btn(m.identity.symbol,()=>choose(m),"text");
      open.setAttribute("aria-label","查看成分 "+m.identity.symbol);
      return [row(dot,open),bold(pct(m.weight)),p?[p.date,p.date!==r.month?sub("早于统计月"):null]:"未披露"];
    },"缺少已确认的个股权重，请核查基金成分和证券身份。");
    const direct=r.holdings.find(d=>d.id===r.identity.id);
    return panel("当期权重穿透",[
      div("sp-ribbon",blocks),
      weights,
      sub("灰色为未覆盖权重 ",bold(pct(r.uncovered)),"。穿透至个股，不对已知部分重新分配。",
        r.lagging?"另有 "+pct(r.lagging)+" 的持仓月报滞后，未计入同月统计。":""),
      ...r.holdings.map(d=>details(d.id+" · "+d.date+" 成分明细",
        sub(d.source," · 北京 ",time(d.known)),
        list(["稳定编号","直接权重"],d.members,x=>[ids.get(x.id)||x.id,pct(x.weight)])))
    ],sub(direct?"持仓生效 "+direct.date:"未取得当期持仓"));
  }

  function overview(r) {
    const fund=r.identity.asset==="etf";
    const id=r.identity;
    const latest=r.members.filter(m=>m.products[r.product]?.latest);
    return div("sp-summary",
      div("sp-name",row(h("h2",null,id.symbol),tag(fund?"ETF":"个股","info")),sub(id.name)),
      metric(fund?"可穿透证券":"交易市场",fund?r.members.length+" 只":id.market,fund?"仅计可识别个股":id.currency),
      metric(fund?"未覆盖权重":"可见产品",fund?pct(r.uncovered):products.filter(k=>r.members[0]?.products[k]?.latest).length+" 类",
        fund?"成分缺口保留":"本批月度资料"),
      metric(r.product+(fund?" 同月收入可算":" 最近观测"),fund?pct(r.coverage):(latest[0]?.products[r.product].latest.date||"—"),
        fund?"环比可算 "+pct(r.comparable_coverage):"最新可用月份"),
      metric("复权收盘变化",delta(r.adjusted_return),r.return_start&&r.return_end?r.return_start+" 至 "+r.return_end:"缺可比窗口"));
  }

  function priceChart(series) {
    const fields=[["spot","现货价","#177769"],["contract","合约价","#5171b1"],["asp","实现均价","#b26b20"]];
    const base=series.latest;
    const same=x=>["currency","spec","volume_unit"].every(k=>x[k]===base[k]);
    const original=series.history.slice(-12);
    const values=original.filter(same).flatMap(x=>fields.map(([k])=>x[k])).filter(finite);
    if(!values.length) return missing("缺少当前规格的价格记录。");
    const min=Math.min(...values),max=Math.max(...values),pad=(max-min)*.16||max*.08||1;
    const lo=min-pad, hi=max+pad;
    const xAt=i=>original.length===1?260:60+i*414/(original.length-1);
    const yAt=v=>144-(v-lo)/(hi-lo)*128;
    const plot=svg("svg",{viewBox:"0 0 496 177",class:"sp-plot",role:"img",
      "aria-label":"最近十二期内同规格现货、合约和实现均价。逐期明细在下方表格。"});
    for(let i=0;i<=3;i++) {
      const v=lo+(hi-lo)*i/3, y=yAt(v);
      plot.append(svg("line",{x1:60,x2:474,y1:y,y2:y,stroke:"#e5ebed"}),
        svg("text",{x:51,y:y+4,"text-anchor":"end"},Number(v.toPrecision(4)).toString()));
    }
    original.forEach((d,i)=>{
      if(original.length<=6||i===original.length-1||(i%3===0&&i!==original.length-2))
        plot.append(svg("text",{x:xAt(i),y:166,"text-anchor":"middle"},d.date.slice(2,7)));
    });
    for(const [field,name,color] of fields) {
      let previous=null;
      original.forEach((d,i)=>{
        const value=d[field];
        if(!same(d)||!finite(value)) {previous=null;return}
        const x=xAt(i), y=yAt(value);
        const month=Number(d.date.slice(0,4))*12+Number(d.date.slice(5,7));
        if(previous&&month===previous.month+1) {
          plot.append(svg("line",{x1:previous.x,y1:previous.y,x2:x,y2:y,stroke:color,"stroke-width":2.5}));
        }
        const point=svg("circle",{cx:x,cy:y,r:4,fill:color,stroke:"#fff","stroke-width":1.3});
        point.append(svg("title",{},d.date+" · "+name+" "+num(value)));
        plot.append(point);
        previous={x,y,month};
      });
    }
    const legend=fields.map(([k,label,color])=>{
      const key=svg("svg",{width:14,height:9,"aria-hidden":true});
      key.append(svg("rect",{width:14,height:4,rx:2,y:2,fill:color}));
      return row(key,sub(label),bold(num(base[k])),delta(series.changes[k]));
    });
    return stack(div("row sp-legend",legend),plot,sub("近 12 期可比报价。规格、币种或数量单位不同，月份或数值缺失时断开。涨跌幅按相邻月份计算。"));
  }

  function supplyView(r,m,choose) {
    const s=m.products[r.product], d=s.latest, c=s.changes;
    const history=[...s.history].reverse();
    const price=panel(r.product+" · "+m.identity.symbol,
      d ? [
        priceChart(s),
        row(sub(d.date+" · "+d.spec),tag(d.currency+" / "+d.volume_unit,"info")),
        div("sp-mini",
          metric("现货相对合约",pct(s.spot_premium,true)),
          metric("出货环比",delta(c.shipments)),
          metric("库存月数",num(s.inventory_months)))
      ]:missing("这只股票未披露所选产品。可改查其他产品或成分股。"));
    const compare=panel("三类产品对照",[
      list(["产品","最近报告期","现货环比","合约环比","均价环比","出货环比","库存环比","产能环比","开支环比"],
        products,k=>{
          const a=m.products[k], ch=a.changes;
          return [k===r.product?tag(k,"info"):bold(k),a.latest?.date||"未见",
            ...["spot","contract","asp","shipments","inventory","capacity","capex"].map(f=>delta(ch[f]))];
        }),
      sub("各产品分别按相邻可比月计算。横线表示缺项、基数无效或口径变化。不同规格的价格和不同币种的金额不直接相加。")
    ],tag(m.identity.symbol));
    const trend=panel("逐月供需记录",[
      list(["月末 / 规格","币种 / 单位","现货","合约","实现均价","单位成本","出货","库存","产能","资本开支","版本 / 来源"],
        history,t=>[[bold(t.date),sub(t.spec)],t.currency+" / "+t.volume_unit,...["spot","contract","asp","unit_cost",
          "shipments","inventory","capacity","capex"].map(k=>num(t[k])),
          details("第 "+t.version+" 版",sub(t.source),sub(time(t.known)),t.reason?sub(t.reason):null)]),
      sub("价格和成本按每个数量单位计。资本开支按表中币种，出货、库存和产能按各行原始单位。库存月数采用月末库存除以当月出货。")
    ],tag(r.product,"info"));
    const lead=s.lead_check;
    const facts=panel("价格传导与反证",[
      lead?div("sp-mini",metric("连续可比窗口",lead.eligible+" 组"),metric("现货下跌",lead.drops+" 次"),
        metric("次月合约跟跌",lead.followed+" 次","走平 "+lead.flat+" 次 · 上涨 "+lead.rose+" 次")):null,
      s.signals.length?items(s.signals):missing("暂无足够资料检验本期变化。"),
      !s.comparable&&s.comparison_reason?sub(s.comparison_reason):null,
      s.warnings.length?div("note caution",items(s.warnings)):null,
      sub("现货、合约与公司实现均价分别观察。即使方向一致，单月变化也不能确定传导时滞或需求弹性。")
    ]);
    const context=r.identity.asset==="etf"?exposure(r,choose):facts;
    return stack(div("sp-grid",price,context),compare,context===facts?null:facts,trend);
  }

  function pressureEditor(assumptions) {
    const names=["价跌量增","量价齐跌"];
    const columns=[["price","均价变化"],["volume","出货变化"],["cost","单位成本变化"]];
    const rows=assumptions.map((s,i)=>div("sp-hyp",bold(names[i]),columns.map(([k,title])=>{
      const n=input(+(s[k]*100).toPrecision(14),{type:"number",step:"any",required:true,id:"supply-"+i+"-"+k,
        "aria-label":names[i]+title+"（%）"});
      n.oninput=()=>n.setCustomValidity("");
      return field(title+"（%）",n);
    })));
    const box=div("sp-assumptions",rows);
    function read() {
      const result=[];
      for(const [i,row] of rows.entries()) {
        const values={};
        for(const [k] of columns) {
          const control=row.querySelector("#supply-"+i+"-"+k), n=control.valueAsNumber;
          let error="";
          if(k==="price"&&!(n>-100&&n<0)) error="均价降幅须在 −100% 与 0% 之间。";
          if(k==="volume"&&!(i?n>=-100&&n<0:n>0&&n<=1000))
            error=i?"出货降幅须不低于 −100% 且小于 0%。":"出货增幅须大于 0% 且不超过 1,000%。";
          if(k==="cost"&&!(n>=-100&&n<=1000)) error="成本变化须在 −100% 至 1,000% 之间。";
          control.setCustomValidity(error);
          if(!control.checkValidity()) return {invalid:control};
          values[k]=n/100;
        }
        result.push(values);
      }
      return {values:result};
    }
    return {box,read};
  }

  function pressure(r,m,editor) {
    const s=m.products[r.product], d=s.latest, b=s.bridge||{}, c=s.changes;
    const currency=d?.currency||"原币", units="百万 "+currency;
    return stack(
      panel("当月产品收入与毛利",d?[
        div("sp-mini",metric("收入 · "+units,million(s.revenue),delta(c.revenue)),
          metric("毛利 · "+units,million(s.gross_profit),delta(c.gross_profit)),metric("毛利率",pct(s.margin))),
        sub("以实现均价乘出货量估算产品收入。毛利另扣单位成本，不含其他产品、期间费用与财务损益。")
      ]:missing("缺少该产品的可见月报。"),tag(m.identity.symbol+" · "+r.product,"info")),
      panel("收入变化拆分",finite(b.total)?[
        div("sp-mini sp-four",metric("价格影响",million(b.price)),metric("出货影响",million(b.volume)),
          metric("量价交互",million(b.interaction)),metric("收入差额",million(b.total))),
        sub("前期出货 × 均价变化额，加前期均价 × 出货变化量，再加二者变化量的乘积。")
      ]:missing(s.comparison_reason||"缺少相邻月份的可比均价或出货量。"),sub(units)),
      editor,
      panel("压力测试结果",[
        list(["情景","均价","出货","单位成本","收入","收入变化","毛利","毛利变化","毛利率"],
          s.scenarios,x=>[bold(x.name),num(x.asp),num(x.shipments),num(x.unit_cost),million(x.revenue),
            delta(x.revenue_change),million(x.gross_profit),delta(x.profit_change),pct(x.margin)]),
        sub("收入与毛利为 "+units+"，价格与成本为 "+currency+" / "+(d?.volume_unit||"基础单位")+"。变化相对当前月度观察值。"),
        ...s.scenarios.filter(x=>x.reason).map(x=>sub(x.name+" · "+x.reason))
      ],tag(r.product)),
      panel("需要多少出货才能抵消降价",[
        list(["情景","假设均价变化","假设出货变化","维持收入所需量变","维持毛利所需量变"],
          s.scenarios.map((x,i)=>[x,r.assumptions[i]]),([x,a])=>[bold(x.name),pct(a.price,true),pct(a.volume,true),
            pct(x.break_even_volume,true),pct(x.gross_break_even_volume,true)]),
        sub("若原始或假设单位毛利非正，维持毛利所需增幅无法按同一公式解释。即使达到保收入门槛，毛利仍可能下降。")
      ]));
  }

  function relationships(r,m) {
    const deals=m.deals;
    return stack(
      panel("客户与出资方分布",[
        list(["客户 / 出资方","关联供应商","涉及产品","事项数","其中拟议","其中已付"],
          r.relationships||[],x=>[bold(x.customer),x.suppliers.join("、"),x.products.join("、"),
            String(x.agreements),String(x.proposed),String(x.paid)],
          "当前查询范围未见拟议或仍有效的客户和出资关系。"),
        sub("按整个查询范围统计，剔除已取消或到期事项。合同、预付及配套融资可能属于同一项目，单列笔数，不合计金额。")
      ],tag(r.identity.symbol,"info")),
      panel("客户与供应商",[
        list(["客户 → 供应商","产品 / 类型","当前状态","金额 · 原币百万","生效 / 公开时间","原始条款"],
          deals,d=>[[bold(d.customer),sub("→ "+m.identity.symbol)],[d.product,sub(instruments[d.instrument])],
            tag(statuses[d.status],d.active?"info":""),[million(d.amount),sub(d.currency)],
            [d.date,sub(time(d.known))],details(d.deal,d.terms,sub(d.source),d.reason?sub(d.reason):null)],
          "该成分没有已披露的客户或融资记录。"),
        sub("展示所选公司的全部产品。按交易编号取截点内最新状态。拟议、签约与实际支付分别核查，不跨币种合计。")
      ],tag(m.identity.symbol,"info")),
      panel("供应保障与股东代价",[
        list(["交易编号 / 类型","可支持的判断","待核与反证","原新增股数 · 百万股","原行权价","潜在摊薄"],
          deals,d=>[[bold(d.deal),sub(instruments[d.instrument])],d.meaning,d.caution,
            [million(d.new_shares),finite(d.adjusted_new_shares)&&d.adjusted_new_shares!==d.new_shares?
              sub("拆并后 "+million(d.adjusted_new_shares)):null],
            [num(d.strike),d.strike==null?null:sub(d.currency)],pct(d.dilution)]),
        div("note","先核对产品稀缺性、付款条件和资金用途，再核对毛利、扩产回报、股本与买入成本。大客户愿意出资不等于投资者可以按任意价格买入。")
      ]));
  }

  function shareholder(m) {
    const f=m.company, a=f.current, b=f.previous;
    const money=a?.currency||m.identity.currency;
    return stack(
      panel("公司经营与每股结果",a?[
        div("sp-mini sp-four",metric("收入 · 百万 "+money,million(f.revenue),delta(f.revenue_growth)),
          metric("归母净利 · 百万 "+money,million(f.net_income),delta(f.profit_growth)),
          metric("期末股数 · 百万股",million(f.shares),delta(f.share_growth)),
          metric("每股利润估算 · "+money,num(f.eps),delta(f.eps_growth))),
        list(["报告期","币种 / 准则","营收","归母净利","经营现金流","资本开支","股数 · 百万股","来源"],
          [a,b].filter(Boolean),d=>[[bold(d.date),sub(d.period)],[d.currency,sub(d.standard)],
            ...["revenue","net_income","cfo","capex","shares"].map(k=>million(d[k]==null?null:d[k]*d.unit)),d.source]),
        sub("金额按各期原币百万计。每股利润使用期末普通股股数估算，不替代已披露的加权平均每股收益。"),
        row(sub("最近全年经营现金流减资本开支 · 百万 "+money),bold(million(f.fcf)))
      ]:missing("未见可用的全年财报。产品月度毛利不能替代公司利润。"),tag(m.identity.symbol)),
      div("grid2",
        panel("潜在稀释",[
          div("sp-mini sp-pairs",metric("潜在新增 · 百万股",million(f.potential_shares)),
            metric("已签及已付摊薄",pct(f.contracted_dilution)),metric("含拟议摊薄",pct(f.dilution)),metric("模拟每股利润",num(f.pro_forma_eps))),
          sub("假设全部行权且利润不变。含拟议情形另计尚未确认的新增股份。请核对协议状态、可能行权时间及已入账股份。")
        ]),
        panel("股价表现",[
          row(metric("复权收盘变化",delta(f.adjusted_return)),sub((f.return_start||"—")+" 至 "+(f.return_end||"—"))),
          sub("只比较窗口两端的复权价格，未计个人买入成本、税费及汇率，不能直接当作个人总回报。")
        ])),
      notes("公司口径与待核事项",f.warnings));
  }

  function evidence(r,verifier) {
    const labels={supply:"供需月报",commitment:"客户与融资",holding:"基金持仓",identity:"证券身份",
      statement:"财报",bar:"行情",calendar:"日历",action:"公司行动",flow:"申赎"};
    function save(ext,data) {
      const url=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
      const filename=["supply",r.demo?"demo":"study",r.identity.id.replace(/[^\w.-]/g,"_"),r.product,r.day].join("-");
      h("a",{href:url,download:filename+"."+ext}).click();
      setTimeout(()=>URL.revokeObjectURL(url),2000);
    }
    const buttons=row(
      btn("导出 Markdown",()=>save("md",r.markdown),"sp-export"),
      btn("导出 JSON",()=>save("json",r.json_text),"sp-export primary"),
      btn("选择报告复核",()=>{verifier.open=true;verifier.querySelector("input").focus()}));
    return stack(panel("研究范围与报告",[
      row(tag("V"+r.version),tag(r.demo?"模拟研究":"个人研究","info"),bold(r.identity.symbol),r.product,
        r.strict?"按实际采集":"按首次公开","北京 "+time(r.at)),
      sub("入库时间 ",time(r.imported)," · 入库截止 ",r.vintage?time(r.vintage):"未限定"),
      div("sp-hashes",[["数据批次",r.revision],["证据指纹",r.evidence_hash],["计算指纹",r.fingerprint]]
        .map(([k,v])=>div("",sub(k),h("code",null,v)))),
      buttons,sub(r.identity.asset==="etf"?"报告覆盖完整持仓和全部已穿透公司，切换成分仅改变屏幕展示。":"",
        "JSON 原文件用于按相同版本重算。个人报告含本地资料，请妥善保管。"),
      details("阅读中文报告",h("pre",null,r.markdown))
    ]),panel("截点证据与修订",
      list(["证券 / 编号","资料类型","生效 / 期间","本版公开 · 北京","实际采集 · 北京","来源 / 使用范围","版本与指纹"],
        [...r.evidence].reverse(),d=>[d.id,[labels[d.kind]||d.kind,sub(d.product||d.period||"")],d.date,
          time(d.known),time(d.collected),[d.source,sub(d.license||"未注明")],
          details("第 "+d.version+" 版",short(d.sha256),h("pre",null,JSON.stringify(d,null,2)))])));
  }

  function review() {
    const file=input("",{type:"file",accept:".json,application/json","aria-label":"选择供需 JSON 报告"});
    const note=h("div",{role:"status"});
    file.onchange=()=>note.replaceChildren();
    const verify=btn("复核 JSON",async()=>{
      const selected=file.files[0];
      const current=()=>file.isConnected&&selected===file.files[0];
      const warn=msg=>note.replaceChildren(div("note caution",msg));
      if(!selected) return warn("请选择此前导出的供需 JSON 报告。");
      if(selected.size>6*1024*1024) return warn("超过 6 MiB，请按使用指南用 --verify 离线复核。");
      note.replaceChildren(sub("正在按原数据和假设重算…"));
      let report_text;
      try {report_text=new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer())}
      catch {if(current()) warn("请选择 UTF-8 编码的 JSON 文件。");return}
      if(!current()) return;
      try {
        const res=await api("supply.verify",{report_text});
        if(!current()) return;
        if(!res.verified) return warn("复核未通过，请检查原始报告。");
        note.replaceChildren(div("note",row(bold("已按原版本重算一致"),res.id,res.day,"报告 ",short(res.fingerprint),
          "批次 ",short(res.revision))));
      } catch(e) {if(current()) warn("报告复核未通过。"+e.message)}
    });
    return details("复核已导出的报告",sub("选择当前模式导出的原始 JSON。复核不会改动下方研究结果。"),
      row(file,verify),note);
  }

  register("supply",async ctx=>{
    const root=div("supply stack");
    const verifier=review();
    const sources=row(template(),btn("前往数据质量",()=>go("quality"),"small"));
    const versions=ctx.demo?{revisions:[]}:await api("supply.list");
    if(!ctx.demo&&!versions.revisions.length) {
      root.append(panel("准备个人供需数据",[
        div("note","先下载模板，把模拟内容替换为有权使用的证券身份、持仓、月报、客户合同和财务记录。"),
        sub("到数据质量页预览并确认导入完整批次。也可切换到模拟研究，比较存储 ETF 和单股。"),sources,verifier]));
      return root;
    }
    const q=input(ctx.demo?"DRAM.US":"",{id:"supply-query",maxLength:100,autocomplete:"off",required:true,
      placeholder:"证券代码、名称或稳定编号"});
    const product=select(products,"DRAM",{id:"supply-product"});
    const day=input(ctx.demo?"2026-06-12":time(new Date()).slice(0,10),{id:"supply-day",required:true,type:"date"});
    const at=input(ctx.demo?"2026-06-13T06:00":time(new Date()).replace(" ","T"),
      {id:"supply-at",type:"datetime-local",required:true,step:1});
    const strict=input("",{id:"supply-strict",type:"checkbox"});
    const revision=select([["","最新可用批次"],...versions.revisions.map(x=>
      [x.revision,time(x.imported)+" · "+x.count+" 条 · "+x.revision.slice(0,12)])],"",{id:"supply-revision"});
    const vintage=input("",{type:"datetime-local",step:1,id:"supply-vintage"});
    const past=ctx.demo?null:details("回看历史批次",div("grid2",
      field("个人资料批次 · 北京时间",revision),field("本机入库截止 · 北京时间",vintage)),
      sub("指定版本须在入库截止时刻之前或当时已保存。留空取范围内最新版本。"));
    const alert=h("div",{role:"status",class:"note caution",hidden:true});
    const result=div("stack");
    let seq=0, selected="", tab=0, editor=null, manualTime=false;
    const calculate=btn("重算供需",()=>run(),"primary");
    const demos=ctx.demo?row(...[["ETF 调仓前","DRAM.US","10"],["ETF 调仓后","DRAM.US","12"],
      ["MU.US","MU.US","12"],["000660.KS","000660.KS","12"],["修订对照","DRAM.US","12","10:30"]]
      .map(([label,symbol,d,t])=>btn(label,()=>{
        q.value=symbol;
        product.value="DRAM";
        day.value="2026-06-"+d;
        at.value=t?day.value+"T"+t:"2026-06-"+(+d+1)+"T06:00";
        manualTime=!!t;
        strict.checked=false;
        tab=0;
        selected="";
        return run(true);
      },"small"))):null;
    const toolbar=panel("存储产业链",[
      div("sp-query",field("证券或基金",q),field("产品",product),field("资料日",day),
        field("可用截止 · 北京时间",at),calculate),
      div("row between",h("label",{class:"row muted"},strict,"仅用当时已采集的资料"),demos),
      past,verifier,alert
    ],ctx.demo?[tag("模拟权重与数据","info"),template()]:sources);

    function dirty(message) {
      seq++;
      alert.hidden=false;
      alert.textContent=message;
      result.querySelectorAll(".sp-export").forEach(b=>b.disabled=true);
      result.querySelectorAll(".sp-dirty").forEach(n=>n.hidden=false);
    }
    toolbar.addEventListener("input",e=>{
      if(!verifier.contains(e.target)) dirty("条件已变更，请重算供需。");
    });
    at.oninput=()=>{manualTime=true};
    day.onchange=()=>{
      if(!day.value||manualTime) return;
      const date=new Date(day.value+"T00:00:00Z");
      if(ctx.demo) date.setUTCDate(date.getUTCDate()+1);
      if(finite(date.getTime())) at.value=ctx.demo?date.toISOString().slice(0,10)+"T06:00":day.value+"T23:59:59";
    };
    q.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing) calculate.click()};

    function show(r) {
      editor=pressureEditor(r.assumptions);
      editor.box.oninput=()=>dirty("情景参数已变化，请应用假设。");
      const stale=tag("待重算","warn sp-dirty");
      stale.hidden=true;
      const dirtyNotice=div("note caution sp-dirty","条件已变化，重算后再核对结果。");
      dirtyNotice.hidden=true;
      const controls=panel("调整压力假设",[
        editor.box,row(btn("应用假设",()=>run(),"primary"),btn("还原假设",()=>run(true)),stale),
        sub("填写相对最新月度数据的百分比变化，−20 表示下降 20%。两组假设应用于查询范围内全部成分。")
      ]);
      const pick=select(r.members.map(m=>[m.identity.id,m.identity.symbol+" · "+m.identity.name]),
        selected,{id:"supply-member","aria-label":"选择成分股"});
      const defaultMember=r.members.find(m=>m.identity.id===selected)||
        r.members.find(m=>m.identity.id==="MU"&&m.products[r.product]?.latest)||
        r.members.find(m=>m.products[r.product]?.latest)||r.members[0];
      const body=div("stack"),tabs=div("tabs");
      const pages=["板块与产品","量价压力","客户与融资","公司与股东","证据与导出"];
      const buttons=pages.map((name,i)=>btn(name,()=>change(i)));
      tabs.append(...buttons);
      function choose(m) {
        selected=pick.value=m.identity.id;
        change(tab);
      }
      function change(i) {
        tab=i;
        buttons.forEach((b,j)=>{
          b.classList.toggle("active",i===j);
          b.setAttribute("aria-pressed",i===j);
        });
        const m=r.members.find(x=>x.identity.id===selected);
        if(i===4) {
          body.replaceChildren(evidence(r,verifier));
          body.querySelectorAll(".sp-export").forEach(b=>b.disabled=!dirtyNotice.hidden);
          return;
        }
        if(!m) return body.replaceChildren(missing("没有可分析的成分或企业资料，请核对证券身份与持仓生效时刻。"));
        const page=[()=>supplyView(r,m,choose),()=>pressure(r,m,controls),()=>relationships(r,m),()=>shareholder(m)];
        body.replaceChildren(page[i]());
      }
      if(defaultMember) choose(defaultMember);
      else change(tab);
      pick.onchange=()=>choose(r.members[pick.selectedIndex]);
      const selectedRow=r.identity.asset==="etf"&&defaultMember ?
        h("label",{class:"row sp-member"},sub("查看成分"),pick) : tag(r.identity.symbol,"info");
      const simulated=!ctx.demo&&r.evidence.some(x=>/模拟|虚构/.test(x.source));
      result.replaceChildren(...(simulated?[div("note caution","当前批次含模拟来源，请勿视为真实持仓、股价或经营数据。")]:[]),
        overview(r),...(r.summary.length?[div("note",items(r.summary))]:[]),
        div("row between",tabs,selectedRow),dirtyNotice,body,
        ...[notes("待核事项与反证",r.warnings)].filter(Boolean),
        sub("截点 ",r.day," · 北京 ",time(r.at)," · 批次 ",short(r.revision),
          "。模拟数据只用于练习，供需情景不代表投资建议或讲者指令。"));
    }

    async function run(reset=false) {
      if(past&&!vintage.validity.valid) past.open=true;
      for(const c of [q,day,at,vintage]) if(!c.reportValidity()) return;
      if(!q.value.trim()) {q.focus();return}
      const params={q:q.value.trim(),product:product.value,day:day.value,at:local(at.value),strict:strict.checked};
      if(revision.value) params.revision=revision.value;
      if(vintage.value) params.vintage=local(vintage.value);
      if(!reset&&editor) {
        const model=editor.read();
        if(model.invalid) {
          result.querySelector(".tabs button:nth-child(2)").click();
          model.invalid.reportValidity();
          return;
        }
        params.assumptions=model.values;
      }
      dirty("正在核对持仓与供需资料…");
      const token=seq;
      try {
        const r=await api("supply.run",params);
        if(token!==seq) return;
        show(r);
        alert.hidden=true;
      } catch(e) {
        if(token!==seq) return;
        alert.textContent=e.message+" 请核对证券、数据版本和时刻。";
        if(!e.shown) throw e;
      }
    }
    root.append(toolbar,result);
    if(ctx.demo) await run(true);
    else result.append(div("note","输入证券或基金代码后重算。产品与合同按可见版本查阅。"));
    return root;
  });
})();
