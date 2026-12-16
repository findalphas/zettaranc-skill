(() => {
  "use strict";
  const {register,h,btn,select,panel,tag,row,div,stack,plain,fmt}=window.Desk;
  const {sub,bold,details,short,time,listing,downloads,queryPage}=window.Desk.reportTools;
  const list=lines=>h("ul",null,lines.map(t=>h("li",null,t)));
  const ratio=v=>v==null?"—":fmt(v*100)+"%";
  const money=v=>fmt(v,3);
  const signed=v=>plain((v>0?"+":"")+money(v),"num "+(v>0?"positive":v<0?"negative":""));
  const number=v=>v==null?"—":Number(v).toLocaleString("zh-CN",{maximumSignificantDigits:15});
  const audit=s=>s==="matched"?tag("对账一致","good"):s==="mismatch"?tag("对账差异","bad"):tag("未附账单");
  const status=s=>tag(s,({"超限":"bad","范围内":"good","待核":"warn"})[s]||"");
  const fact=(label,value,hint)=>div("al-fact",sub(label),div("al-value",value),hint?sub(hint):null);
  const factors=[
    ["benchmark","基准","期初全部净值按基准变动的金额"],
    ["allocation","仓位","实际期初持仓与全部净值的基准收益差"],
    ["selection","选股","期初持仓价格变动减同额基准收益"],
    ["timing","择时","成交价与区间末价之差，卖出反向计入"],
    ["fx","汇率","含外币现金及持仓价格和汇率的交叉影响"],
    ["fees","费用","成交手续费折算为本位币"],
    ["income","分红","流水中已收到的净分红"]
  ];
  const svg=(name,props,...children)=>{
    const n=document.createElementNS("http://www.w3.org/2000/svg",name);
    for(const [key,value] of Object.entries(props)) n.setAttribute(key,value);
    n.append(...children);
    return n;
  };

  // 只绘制后端给出的估值。中间缺项会把折线分为两段，不能跨过缺口连线。
  function plot(history,key,title,format) {
    const values=history.map(p=>p[key]), points=values.filter(Number.isFinite);
    const loss=key==="drawdown";
    if(!points.length) return {view:div("note caution",title+"缺少可用数据。"),mark:()=>{}};
    let low=Math.min(...points),high=Math.max(...points);
    if(low===high) {
      const pad=loss ? .01 : Math.max(Math.abs(low)*.01,.0001);
      low-=pad;
      if(!loss) high+=pad;
    }
    const at=i=>values.length===1?300:6+588*i/(values.length-1);
    const y=v=>6+88*(high-v)/(high-low);
    const chart=svg("svg",{viewBox:"0 0 600 100",preserveAspectRatio:"none","aria-hidden":"true"});
    for(const h of [6,50,94]) chart.append(svg("line",{x1:0,x2:600,y1:h,y2:h,class:"al-grid"}));
    let segment=[];
    function finish() {
      if(!segment.length) return;
      const line=segment.map(([x,y])=>x+","+y).join(" ");
      const base=loss?6:94;
      chart.append(svg("polygon",{points:segment[0][0]+","+base+" "+line+" "+segment.at(-1)[0]+","+base}),
        svg("polyline",{points:line}));
      if(segment.length===1||values.length<=24) for(const [x,y] of segment)
        chart.append(svg("circle",{cx:x,cy:y,r:2.2}));
      segment=[];
    }
    values.forEach((v,i)=>Number.isFinite(v)?segment.push([at(i),y(v)]):finish());
    finish();
    const marker=svg("line",{class:"al-cursor",y1:0,y2:100});
    chart.append(marker);
    return {
      view:div("al-plot"+(loss?" al-loss":""),div("al-axis",plain(format(high)),bold(title),plain(format(low))),chart),
      mark:i=>{marker.setAttribute("x1",at(i));marker.setAttribute("x2",at(i))}
    };
  }

  function curve(history) {
    const net=plot(history,"index","单位净值",v=>fmt(v,4));
    const dd=plot(history,"drawdown","回撤",ratio);
    const plots=div("al-chart",net.view,dd.view);
    const readout=div("row al-readout");
    const choose=select(history.map((p,i)=>[String(i),p.date]),String(history.length-1),{"aria-label":"查看估值日"});
    function show(i) {
      const p=history[i];
      net.mark(i);dd.mark(i);choose.value=String(i);
      readout.replaceChildren(row(sub("单位净值"),bold(fmt(p.index,4))),
        row(sub("回撤"),bold(ratio(p.drawdown))),row(sub("区间收益"),bold(ratio(p.period_return))));
    }
    choose.onchange=()=>show(+choose.value);
    for(const graph of plots.querySelectorAll("svg")){
      graph.onpointermove=graph.onclick=e=>{
        const box=graph.getBoundingClientRect();
        const t=((e.clientX-box.left)/box.width-.01)/.98;
        show(Math.round(Math.max(0,Math.min(1,t))*(history.length-1)));
      };
    }
    show(history.length-1);
    return panel("净值与回撤",[
      readout,plots,div("row between",sub(history[0].date),sub(history.length+" 个估值日"),sub(history.at(-1).date)),
      sub("期初净值为 1。出入金按期末发生处理。横轴按估值日等距排列，缺口之后不拼接累计收益。")
    ],choose);
  }

  function contributions(parts) {
    if(!parts) return div("note caution","七项拆分暂不完整。请查看区间明细，补齐期初、期末报价和汇率，核对基准及账单。");
    const peak=Math.max(...factors.map(([k])=>Math.abs(parts[k])))||1;
    return div("al-attribution",factors.map(([k,label])=>{
      const amount=parts[k], width=Math.abs(amount)*49/peak;
      return div("al-part",plain(label),svg("svg",{viewBox:"0 0 100 12",preserveAspectRatio:"none","aria-hidden":"true"},
        svg("rect",{class:"al-track",x:0,y:2,width:100,height:8}),
        svg("rect",{class:amount>=0?"al-plus":"al-minus",x:amount>=0?50:50-width,y:2,width,height:8}),
        svg("line",{x1:50,y1:0,x2:50,y2:12,class:"al-zero"})),signed(amount));
    }),div("row between al-total",bold("归因合计"),signed(parts.total)),
    sub("与账面损益的差额 ",number(parts.residual),"。各项独立显示，核对时使用原精度。"));
  }

  function overview(r,open) {
    const b=r.book,s=r.risk;
    const warnings=[];
    if(b.reconciliation==="mismatch") warnings.push("对账有差异，账面金额仅供核查。请先到「持仓与预算」确认差异。");
    else if(b.reconciliation==="unchecked") warnings.push("未附期末对账单。当前金额仅按流水复原。");
    if(!b.attribution) warnings.push("全段归因不可用。请在「收益归因」查看各期缺项，横线代表无法核实。");
    return stack(warnings.length?div("note caution",list(warnings)):null,
      div("al-kpis stats",fact("期末账面净值 · "+b.base,money(b.nav),"净入金 "+money(b.funding)),
        fact("累计账面损益",signed(b.pnl),"已扣成交费用，含净分红"),
        fact("时间加权收益率",ratio(b.total_return),b.intervals+" 个估值区间"),
        fact("最大回撤",ratio(b.max_drawdown),"按单位净值计算")),
      div("al-main",curve(b.history),
        panel("损益来源 · "+b.base,[contributions(b.attribution),
          row(btn("逐期核对归因",()=>open(1),"text"),sub("覆盖 ",b.covered," / ",b.intervals," 个区间"))],audit(b.reconciliation))),
      panel("仓位与风险预算",[
        div("al-checks",s.budgets.map(x=>div("al-check",div("row between",bold(x.label),status(x.status)),
          row(bold(ratio(x.actual)),sub("上限 ",ratio(x.limit))),sub(x.detail)))),
        div("row between",sub("底层持仓未覆盖 ",ratio(s.uncovered_ratio),"。仅核对已登记的限额。"),
          row(btn("查看 ETF 穿透",()=>open(3),"text"),btn("核对压力情景",()=>open(5),"text")))
      ],btn("持仓明细",()=>open(2),"small")));
  }

  function attribution(b,closing) {
    const rows=b.history.slice(1);
    const selectPeriod=select([["all","全部区间"],...rows.map((x,i)=>[String(i),b.history[i].date+" 至 "+x.date])],
      "all",{"aria-label":"归因区间"});
    const body=div("stack");
    function update(){
      const all=selectPeriod.value==="all", item=all?b:rows[+selectPeriod.value];
      body.replaceChildren(row(bold("账面损益"),signed(item.pnl),sub(b.base)),
        contributions(item.attribution),!all&&item.issues.length?div("note caution",list(item.issues)):div(""));
    }
    selectPeriod.onchange=update;
    update();
    return stack(div("grid2",
      panel("七项归因",body,selectPeriod),
      panel("如何读懂归因",[
        row(bold("期末基准"),plain(closing.benchmark_name),sub("点位 ",closing.benchmark??"—")),
        div("al-definitions",factors.map(([,name,desc])=>div("",bold(name),plain(desc)))),
        sub("按本位币金额逐期相加。选股和择时是指定基准与价格下的拆分，无法证明交易能力。")
      ],tag("完整覆盖 "+ratio(b.coverage)))),
      panel("逐期核算 · "+b.base,[
        listing(["估值日","期末净值","外部净流入","损益","收益率","单位净值","回撤","归因合计","差额","核查"],
          b.history,p=>[p.date,money(p.nav),signed(p.flow),signed(p.pnl),ratio(p.period_return),
            fmt(p.index,4),ratio(p.drawdown),money(p.attribution?.total),number(p.attribution?.residual),
            [audit(p.reconciliation),p.issues.length?sub(p.issues.join("　")):null]]),
        sub("首行建立期初净值，不参与区间归因。缺失区间不视作零，单期可复核时允许单独查看。")
      ]));
  }

  function positions(b,risk) {
    const diffs=b.history.flatMap(p=>p.differences.map(d=>({...d,date:p.date})));
    return stack(
      diffs.length?panel("先核对账单差异",[
        div("note caution","请核查原币现金、遗漏流水与证券份额。更正应保留原批次，不能直接删掉差异。"),
        listing(["估值日","科目","币种或证券","按流水","按账单","差额"],diffs,
          d=>[d.date,d.item==="cash"?"现金":"份额",d.key,number(d.ledger),number(d.statement),number(d.difference)])
      ]):null,
      panel("期末预算",[
        listing(["项目","当前","上限","结果","核对依据"],risk.budgets,
          x=>[x.label,ratio(x.actual),ratio(x.limit),status(x.status),x.detail]),
        sub("限额来自当前资料。没有设置限额时只列实际值。")
      ],audit(b.reconciliation)),
      panel("直接持仓",[
        listing(["证券","币种","份额","其中动态仓","收盘价","折算汇率","折合 "+b.base],b.positions,
          p=>[p.symbol,p.currency,number(p.shares),number(p.trade_shares),number(p.price),number(p.fx),money(p.value)],"当前无持仓。"),
        sub("底仓与动态仓合并估值。每单位外币折合的本位币金额为折算汇率，缺价或缺汇率时保留空缺。")
      ],bold("合计 "+money(b.invested_value)+" "+b.base)),
      panel("各币种现金",listing(["币种","原币余额","折算汇率","折合 "+b.base],b.cash,
        x=>[x.currency,number(x.amount),number(x.fx),money(x.value)]),bold("合计 "+money(b.cash_value)+" "+b.base)));
  }

  function exposure(s,b) {
    return stack(div("stats al-kpis",
      fact("直接持股",money(s.direct),b.base),fact("基金穿透",money(s.indirect),b.base),
      fact("未覆盖金额",money(s.uncovered),"占持仓 "+ratio(s.uncovered_ratio)),
      fact("重叠标的合计敞口",money(s.overlap),"已计入直接持股与基金穿透")),
    panel("按底层证券合并 · "+b.base,[
      div("note","股票直持、基金穿透和未覆盖三项共同构成持仓市值。重叠金额只作提示，请勿再次加总。"),
      listing(["底层证券","直持","经基金持有","合计敞口","占净值","资金来源"],s.exposures,
        p=>[[bold(p.symbol),p.sources.includes("直持")&&p.sources.length>1?sub("持仓重叠"):null],
          money(p.direct),money(p.indirect),money(p.total),ratio(p.weight),p.sources.join("、")],"没有已识别的底层证券。"),
      sub("只用当前截点内可见的成分表，未识别部分不摊回已知证券。权重分母含现金。")
    ],tag("持仓市值 "+money(b.invested_value))));
  }

  function dependencies(s) {
    const symbols=[...new Set(s.correlations.flatMap(x=>[x.left,x.right]))];
    const filter=select([["","全部持仓"],...symbols],"",{"aria-label":"按证券筛选相关性"});
    const rows=div("stack");
    function show() {
      const pairs=s.correlations.filter(p=>!filter.value||[p.left,p.right].includes(filter.value));
      rows.replaceChildren(listing(["证券一","证券二","相关系数","有效区间 / 全部","覆盖率","说明"],pairs,
        p=>[p.left,p.right,fmt(p.value,4),p.covered+" / "+p.intervals,ratio(p.coverage),p.reason||"共同有效区间"],
        "至少需要两只期末持仓，才能进行两两比较。"));
    }
    filter.onchange=show;
    show();
    return panel("直接持仓的价格相关性",[
      sub("按本位币折算的相邻估值区间价格收益率计算。只比较两只证券都可核实的区间。"),rows,
      div("note","系数越接近 1，两者在样本中越倾向同向变化。共同有效区间少于 3 个或收益率没有波动时留空。请结合样本数量解读。")
    ],filter);
  }

  function scenarios(b,s,closing) {
    const explain=obj=>Object.entries(obj).map(([key,v])=>key+" "+ratio(v)).join("、")||"未另设";
    return panel("压力情景 · "+b.base,[
      div("note","先施加底层价格变化，再折算直接持仓的计价货币。汇率影响包括外币现金和价格与汇率的交叉项。"),
      listing(["情景","价格影响","汇率影响","合计损益","压力后净值","损失占净值","穿透覆盖","预算"],s.scenarios,
        x=>[bold(x.name),signed(x.price_pnl),signed(x.fx_pnl),signed(x.pnl),money(x.nav),ratio(x.loss),
          ratio(x.coverage),[status(x.status),sub(x.detail)]],"该期没有登记压力情景。"),
      closing.scenarios.length?listing(["输入假设","通用价格变化","单独标的变化","汇率变化"],closing.scenarios,
        x=>[x.name,ratio(x.price),explain(x.overrides),explain(x.fx)]):null,
      sub("单独标的变化替代通用价格变化。未穿透部分按通用冲击估算，情景结果只供压力测试。")
    ],tag("损失上限 "+ratio(s.budgets.find(x=>x.key==="loss")?.limit)));
  }

  function evidence(r,verifier) {
    const kinds={account:"组合账单",identity:"证券身份",holding:"成分表",action:"拆并股"};
    const filter=select([["","全部证据"],...Object.entries(kinds)],"",{"aria-label":"按类别查看证据"});
    const raw=div("stack");
    function draw() {
      const rows=r.evidence.filter(x=>!filter.value||x.kind===filter.value).reverse();
      raw.replaceChildren(listing(["生效日","类别","编号","本版可用 · 北京","采集 · 北京","来源及授权","原始记录"],rows,
        x=>[x.date,kinds[x.kind]||x.kind,x.id,time(x.known),time(x.collected),
          [x.source,sub(x.license||"未注明"),x.reason?sub(x.reason):null],
          details("第 "+x.version+" 版",short(x.sha256),h("pre",null,JSON.stringify(x,null,2)))]));
    }
    filter.onchange=draw;
    draw();
    return stack(panel("复核原始报告",[
      row(tag("V"+r.version),bold(r.account),"资料日 "+r.day,"可用截止 · 北京 "+time(r.at)),
      sub("批次入库 ",time(r.imported)," · 入库截止 ",r.vintage?time(r.vintage):"未限定"),
      div("note",list(r.summary)),
      div("grid3",[["数据批次",r.revision],["证据指纹",r.evidence_hash],["计算指纹",r.fingerprint]]
        .map(([k,v])=>div("",sub(k),h("code",null,v)))),
      downloads("allocation",r.account,r,verifier),
      sub("导出文件含账单及持仓明细，请在本机保管。使用原程序版本和相同数据批次复核 JSON。"),
      details("阅读中文报告",h("pre",null,r.markdown))
    ]),panel("方法与反证",r.reading.length?[
      sub("纪要只作方法对照，不参与盈亏计算。"),
      div("grid2",r.reading.map(n=>h("a",{href:"/reader/pages/"+n.note+".html#"+n.anchor,
        target:"_blank",rel:"noopener"},n.note+" · "+n.anchor+"　"+n.topic+" ↗")))
    ]:sub("当前范围或严格模式下未列出可回查的纪要。")),panel("可见版本与原始证据",raw,filter));
  }

  function report(r,verifier) {
    const b=r.book,s=r.risk;
    const closing=r.evidence.filter(x=>x.kind==="account"&&x.date===r.day).at(-1);
    const tabs=div("tabs"),body=div("stack");
    const entries=[["组合总览",()=>overview(r,open)],["收益归因",()=>attribution(b,closing)],["持仓与预算",()=>positions(b,s)],
      ["ETF 穿透",()=>exposure(s,b)],["相关性",()=>dependencies(s)],["情景压力",()=>scenarios(b,s,closing)],
      ["证据与导出",()=>evidence(r,verifier)]];
    const buttons=entries.map(([label],i)=>btn(label,()=>open(i)));
    tabs.append(...buttons);
    function open(i) {
      buttons.forEach((button,index)=>{
        button.classList.toggle("active",i===index);
        button.setAttribute("aria-pressed",String(i===index));
      });
      body.replaceChildren(entries[i][1]());
      if(tabs.isConnected&&!tabs.contains(document.activeElement)) buttons[i].focus();
    }
    open(0);
    return stack(!r.demo&&r.evidence.some(d=>/模拟|虚构/.test(d.source))?
      div("note caution","本批资料含模拟来源，仅供练习。"):null,
      div("row between",tabs,row(bold(r.account),sub(r.strict?"按实际采集":"按公开时刻"," · 北京 ",time(r.at)))),
      body,
      r.warnings.length?div("note caution",details("研究限制与待核事项 · "+r.warnings.length,list(r.warnings))):null,
      sub("批次 ",short(r.revision),"。仅复核历史流水与假设，不触发下单或调整仓位。"));
  }

  register("allocation",ctx=>queryPage(ctx,{
    kind:"allocation",label:"组合",example:"SIMBOOK",queryLabel:"组合编号",dayLabel:"估值日截止",action:"重算组合",
    title:"按历史账单核算组合收益与风险",
    guide:"下载模板，填入已脱敏的组合流水、账单、报价、汇率和可用时刻。不要填写账户或个人身份信息。",
    presets:[["调仓前","09","23:00"],["对账差异","11","23:00"],["历史缺价","12","20:30"],
      ["补报待收","12","21:15",true],["完整账单","12","23:00"]]
  },report));
})();
