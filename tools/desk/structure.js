(() => {
  "use strict";
  const {register,api,h,btn,field,select,input,table,panel,tag,icon,go,row,div,stack,plain,fmt}=window.Desk;
  const sub=(...nodes)=>div("sub",...nodes);
  const bold=value=>h("strong",null,value);
  const details=(title,...nodes)=>h("details",null,h("summary",null,title),stack(nodes));
  const empty=value=>div("st-empty",value);
  const short=value=>value?h("code",{title:value},value.slice(0,12)):"—";
  const template=()=>h("a",{href:"/zettaranc-research/data/structure-demo.json",download:"structure-demo.json"},
    icon("down",15)," 下载结构模板");
  const items=lines=>h("ul",null,lines.map(line=>h("li",null,line)));
  const metric=(label,value,hint)=>div("st-metric",sub(label),bold(value),hint?sub(hint):null);
  const finite=Number.isFinite;
  const num=(n,d=2)=>!finite(n)?"—":n&&(Math.abs(n)<10**-d||Math.abs(n)>=1e11)?
    n.toExponential(3):fmt(n,d);
  const signed=(n,d=2)=>finite(n)?(n>0?"+":"")+num(n,d):"—";
  const tone=n=>n>0?"positive":n<0?"negative":"";
  const pct=n=>finite(n)?num(n*100)+"%":"—";
  const delta=(n,unit="%")=>plain(finite(n)?signed(n*100)+unit:"—",tone(n));
  const cash=n=>plain(signed(n),tone(n));
  const ratio=n=>finite(n)?num(n)+" 倍":"—";
  const interval=d=>finite(d?.chip_low)&&finite(d?.chip_high)?num(d.chip_low)+" – "+num(d.chip_high):"—";
  const stageTag=name=>tag(name||"待辨",name==="待辨"?"warn":"info");
  const bj=new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",
    day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
  function time(value) {
    if(!value) return "未记录";
    const t=new Date(value);
    if(!finite(t.getTime())) return String(value);
    const fraction=String(value).match(/\.(\d+)(?:Z|[+-]\d{2}:\d{2})$/);
    return bj.format(t)+(fraction?"."+fraction[1]:"");
  }
  const local=value=>(value.length===16?value+":00":value)+"+08:00";
  function notes(title,lines) {
    const unique=[...new Set(lines.filter(Boolean))];
    return unique.length?div("note caution",details(title+" · "+unique.length,items(unique))):null;
  }

  function listing(headers,records,render,message="未见可用资料。") {
    if(!records.length) return empty(message);
    const host=div("stack"),size=12;
    function show(i) {
      const end=Math.min(records.length,i+size);
      const grid=table(headers,records.slice(i,end).map(render));
      grid.tabIndex=0;
      grid.setAttribute("aria-label",headers.join("、"));
      host.replaceChildren(grid);
      if(records.length<=size) return;
      const prev=btn("上一页",()=>show(i-size),"small"),next=btn("下一页",()=>show(end),"small");
      prev.disabled=i===0;
      next.disabled=end>=records.length;
      host.append(div("row end",prev,sub((i+1)+"–"+end+" / "+records.length),next));
    }
    show(0);
    return host;
  }

  function svg(name,attrs,text) {
    const node=document.createElementNS("http://www.w3.org/2000/svg",name);
    for(const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
    if(text!=null) node.textContent=text;
    return node;
  }

  // 以当前截点的复权价绘制。对 OHLC 不完整的交易日只标收盘，不补造 K 线。
  function chart(bars,metrics) {
    if(!bars.length) return empty("无连续可用的日线，请核对交易日历、上市状态和复权价。");
    const complete=b=>[b.open,b.high,b.low,b.close].every(finite);
    const length=bars.length;
    const plot=svg("svg",{class:"st-plot",viewBox:"0 0 600 287",tabindex:0,role:"slider",
      "aria-valuemin":1,"aria-valuemax":length,"aria-label":"复权价格和成交量，左右方向键逐日核对"});
    const levels=[["支撑",metrics.support,"#9b671f","st-low"],["前高",metrics.resistance,"#5468af","st-high"],
      ["原观察位",metrics.anchor_price,"#963b71","st-anchor"]].filter(l=>finite(l[1]));
    const data=bars.flatMap(b=>complete(b)?[b.low,b.high]:[b.close]);
    const floor=Math.min(...data),ceiling=Math.max(...data);
    const span=Math.max(ceiling-floor,Math.abs(ceiling)*.015,.000001);
    const lo=Math.max(0,floor-.1*span),hi=ceiling+.1*span;
    const axis=69,unit=(590-axis)/length,width=Math.min(unit*.62,14),x=i=>axis+unit*(i+.5);
    const y=n=>198-(n-lo)/(hi-lo)*182;
    const maxVolume=Math.max(0,...bars.map(b=>finite(b.volume)?b.volume:0));
    const cursor=svg("rect",{y:8,width:Math.min(unit,28),height:252,rx:3,fill:"#edf3f4"});
    plot.append(cursor);
    for(let i=0;i<=4;i++) {
      const v=lo+(hi-lo)*i/4;
      const label=v>=1e5||v&&v<.001?v.toExponential(1):String(+v.toPrecision(5));
      plot.append(svg("line",{x1:axis,y1:y(v),x2:590,y2:y(v),stroke:"#e2e9ea"}),
        svg("text",{x:axis-9,y:y(v)+4,"text-anchor":"end"},label));
    }
    const legend=[];
    for(const [name,price,color,style] of levels) {
      const onChart=price>=lo&&price<=hi;
      if(onChart) plot.append(svg("line",{x1:axis,x2:590,y1:y(price),y2:y(price),stroke:color,"stroke-dasharray":"5 4"}));
      legend.push(row(plain("",style),name+" "+num(price)+(onChart?"":"（图外）")));
    }
    plot.append(svg("text",{x:axis-9,y:238,"text-anchor":"end"},"成交量"),
      svg("line",{x1:axis,y1:260,x2:590,y2:260,stroke:"#d4dfe0"}));
    const hover=[];
    bars.forEach((b,i)=>{
      const cx=x(i);
      let color="#60777a";
      if(complete(b)) {
        if(b.close!==b.open) color=b.close>b.open?"#c34540":"#0d8367";
        const height=Math.max(1.6,Math.abs(y(b.open)-y(b.close)));
        plot.append(svg("line",{x1:cx,x2:cx,y1:y(b.high),y2:y(b.low),stroke:color,"stroke-width":1.4}),
          svg("rect",{x:cx-width/2,y:(y(b.open)+y(b.close)-height)/2,width,height,fill:color,rx:.8}));
      } else {
        plot.append(svg("circle",{cx,cy:y(b.close),r:3.1,fill:color}));
      }
      if(finite(b.volume)) {
        const height=maxVolume?45*b.volume/maxVolume:0;
        plot.append(svg("rect",{x:cx-width/2,y:260-height,width,height,fill:color,opacity:.68,rx:1}));
      } else plot.append(svg("text",{x:cx,y:255,"text-anchor":"middle"},"–"));
      if(i===0||i===length-1||length>=6&&i===Math.floor(length/2)) {
        plot.append(svg("text",{x:cx,y:281,"text-anchor":"middle"},b.date.slice(5)));
      }
      const area=svg("rect",{x:axis+unit*i,y:6,width:unit,height:257,fill:"transparent"});
      area.addEventListener("pointerenter",()=>inspect(i));
      area.addEventListener("click",()=>inspect(i));
      hover.push(area);
    });
    plot.append(...hover);
    const readout=div("st-readout");
    let active;
    function inspect(j) {
      active=Math.max(0,Math.min(length-1,j));
      const b=bars[active];
      cursor.setAttribute("x",x(active)-Math.min(unit,28)/2);
      const labels=[b.date,"开 "+num(b.open),"高 "+num(b.high),"低 "+num(b.low),"收 "+num(b.close),
        "量 "+num(b.volume,0)+" 股"];
      plot.setAttribute("aria-valuenow",active+1);
      plot.setAttribute("aria-valuetext",labels.join("，"));
      readout.replaceChildren(bold(labels[0]),...labels.slice(1).map(l=>plain(l)));
    }
    inspect(length-1);
    plot.addEventListener("pointerleave",ev=>{if(ev.pointerType==="mouse") inspect(length-1)});
    plot.addEventListener("keydown",ev=>{
      const target={ArrowLeft:active-1,ArrowRight:active+1,Home:0,End:length-1}[ev.key];
      if(finite(target)){ev.preventDefault();inspect(target)}
    });
    return div("st-chart",div("row st-legend",legend),plot,readout,
      sub("红涨绿跌按开收盘比较，灰点仅标收盘。支撑和前高取此前 5 日低点和 10 日高点。"));
  }

  function breadth(m) {
    if(!m.total) return empty("缺当时可见的样本池，无法计算市场广度。");
    const slices=[["上涨",m.up,"#c34540"],["平盘",m.flat,"#90a6aa"],["下跌",m.down,"#0d8367"],
      ["缺项",m.total-m.covered,"#e1e7ea"]];
    let start=0;
    const bar=svg("svg",{class:"st-breadth",viewBox:"0 0 100 2",preserveAspectRatio:"none",role:"img",
      "aria-label":slices.map(([label,count])=>label+count+" 家").join("，")});
    for(const [,count,color] of slices) {
      const width=count*100/m.total;
      bar.append(svg("rect",{x:start,y:0,width,height:2,fill:color}));
      start+=width;
    }
    return div("st-breadth-box",div("row between",bold("上涨占比 "+pct(m.breadth)),sub("日涨跌覆盖 ",m.covered," / ",m.total)),
      bar,div("row between",slices.map(([label,count],i)=>plain(label+" "+count,i===0?"positive":i===2?"negative":"muted"))));
  }

  function overview(r,open) {
    const {phase:p,bars,market:m}=r,metrics=p.metrics,current=bars[bars.length-1];
    const price=panel("量价与参考位",[
      div("st-metrics st-four",metric("复权收盘",num(current?.close)),metric("当日涨跌",delta(metrics.change)),
        metric("相对前五日均量",ratio(metrics.volume_ratio)),metric("筹码区间",metrics.chip_shift||"待核")),
      chart(bars,metrics)
    ],sub(bars.length+" 个交易日 · "+r.identity.currency));
    const lastTwo=r.history.slice(-2);
    const side=panel("阶段判断",[
      row(h("h3",null,p.pattern),p.stage==="待辨"?tag("阶段待辨","warn"):stageTag(p.stage+"假设")),
      div("",p.summary),
      finite(metrics.anchor_price)?div("note caution",metrics.anchor_date,
        p.pattern==="前版待核"?" 现版重算观察位 ":" 原观察位 ",bold(num(metrics.anchor_price)),
        p.pattern==="前版待核"?"，与历史截点存在差异。":"，按原参考价检验失效。"):null,
      lastTwo.length?div("st-path",lastTwo.map(d=>div("st-step",sub(d.date),bold(d.pattern),stageTag(d.stage)))):null,
      btn("查看四种假设与失效条件",()=>open(1),"text"),
      div("st-rule"),
      div("row between",bold("市场广度"),sub(m.emotion||"情绪待核")),
      breadth(m),
      div("st-metrics st-two",metric("标的相对基准",delta(m.excess,""),"五日 · 百分点"),
        metric("板块相对基准",delta(m.sector_excess,""),m.sector?m.sector+" · 五日 · 百分点":"所属板块待核")),
      btn("查看板块与领涨股",()=>open(3),"text")
    ],btn("逐日核对",()=>open(2),"small"));
    return stack(div("st-overview",price,side),
      r.summary.length?div("note",items(r.summary)):null,
      sub("阶段属于竞争假设，价格与成交量不能证明交易者意图。筹码区间按复权价显示。"));
  }

  function hypotheses(p) {
    return stack(div("note","比较四种可能解释，同一组数据可以同时支持多种假设。证据冲突或不足时保留待辨。"),
      div("grid2",p.hypotheses.map(a=>panel(a.name,[
        div("st-pro",bold("支持证据"),a.support.length?items(a.support):sub("暂无可用支持。")),
        div("st-con",bold("反面证据"),a.against.length?items(a.against):sub("暂未见已列条件中的反证。")),
        div("st-rule"),
        div("",sub("替代解释"),a.alternative),
        div("",sub("失效条件"),a.invalidation)
      ],p.stage===a.name?tag("当前候选","info"):null))),
        sub("所有价位均为当前资料版本下的复权价格。结合历史重放核对支撑、前高与假设是否已失效。"),
        p.reading.length?panel("纪要对照与历史反例",[
          sub("下列段落只供查考方法。单篇发布时间未核实，不参与阶段计算。"),
          div("grid2",p.reading.map(r=>h("a",{href:"/reader/pages/"+r.note+".html#"+r.anchor,
            target:"_blank",rel:"noopener"},r.note+" · "+r.anchor+"　"+r.topic+" ↗")))
        ]):null);
  }

  function timeline(r) {
    const dates=r.history;
    return stack(panel("逐日判断与变化",[
      sub("按各日截点独立重算，后续修订不改写此前可见的资料。与当前批次重画的图表可能不同。"),
      div("st-trail",dates.map(d=>div("st-step",sub(d.date.slice(5)),bold(d.pattern),stageTag(d.stage)))),
      listing(["资料日","时点 · 北京","阶段 / 形态","判断依据","复权收盘","支撑","前高","量比","筹码迁移"],dates.slice().reverse(),d=>[
        d.date,time(d.at),[stageTag(d.stage),sub(d.pattern)],d.summary,num(d.close),num(d.support),num(d.resistance),
        ratio(d.volume_ratio),d.chip_shift||"—"])
    ],sub("共 ",dates.length," 个交易日")),
    panel("逐日环境与资金",[
      listing(["资料日","样本池生效","日覆盖","上涨占比","板块五日差值","标的五日差值","基准 ETF 净申购","个股资金净额"],dates.slice().reverse(),d=>[
        d.date,d.pool_day||"—",d.total?d.covered+" / "+d.total:"—",pct(d.breadth),delta(d.sector_excess,""),delta(d.excess,""),
        cash(d.etf_flow),cash(d.net_flow)]),
      sub("差值为相对基准的百分点。资金按原币金额列示，ETF 申赎和个股资金分别核对。")
    ],tag(r.identity.currency)));
  }

  function environment(r,jump) {
    const m=r.market;
    const sector=select([["","全部板块"],...m.sectors.map(s=>s.name)],"",{"aria-label":"按板块筛选成员"});
    const sample=div("stack");
    function update() {
      const members=m.members.filter(d=>!sector.value||d.sector===sector.value);
      sample.replaceChildren(listing(["成分","板块","当日涨跌","五日涨跌","五日相对基准 · 百分点","缺项说明"],members,d=>[
        [!d.symbol||d.id===r.identity.id||d.name==="身份待核"?bold(d.symbol||d.id):btn(d.symbol,()=>jump(d.id),"text"),sub(d.name||d.id)],
        d.sector,delta(d.change),delta(d.five),delta(d.excess,""),sub(d.reason||"—")
      ],"当前条件无可用成分。"));
    }
    sector.onchange=update;
    update();
    return stack(div("grid2",panel("广度与情绪",[
      breadth(m),
      div("st-metrics st-two",metric("涨幅 ≥ 3%",m.covered?m.strong:"—","家"),metric("跌幅 ≥ 3%",m.covered?m.weak:"—","家")),
      sub("上涨占比只按当日涨跌有效的成分计算。情绪描述仅针对本样本。")
    ],tag(m.emotion||"待核","info")),panel("基准与相对强弱",[
      div("st-metrics st-two",metric("基准当日",delta(m.benchmark_change)),metric("基准五日",delta(m.benchmark_five))),
      div("st-metrics st-two",metric("标的五日差值",delta(m.excess,""),"百分点"),
        metric("板块五日差值",delta(m.sector_excess,""),"百分点")),
      sub("所属板块 ",m.sector||"待核"," · 样本池生效日 ",m.pool_day||"待核")
    ],tag(r.benchmark?.symbol||"未选基准"))),
    panel("板块强弱与五日领涨股",[
      listing(["板块","当日覆盖","上涨占比","五日覆盖","五日等权涨跌","相对基准 · 百分点","领涨股","领涨股五日涨跌"],m.sectors,d=>[
        [bold(d.name),d.name===m.sector?sub("标的所属"):null],d.covered+" / "+d.total,pct(d.breadth),
        d.five_count+" / "+d.total,delta(d.five),delta(d.excess,""),d.leader||"—",delta(d.leader_change)
      ],"缺少同日可见的板块分类。"),
      sub("五日差值为板块等权涨跌幅减去同期基准涨跌幅。请检查参与比较的股票数量。")
    ]),
    panel("当期样本成员",[sub("点选成分代码可按相同资料日与截止时刻重新研究该证券。"),sample],sector));
  }

  function funds(r) {
    const m=r.market,bars=r.bars.slice().reverse(),last=bars[0],currency=r.identity.currency;
    return stack(div("grid2",panel("个股资金净额",[
      div("st-metrics st-two",metric("当日",cash(last?.net_flow)),metric("五日累计",cash(m.net_five))),
      sub("当日成交额 ",num(last?.turnover)," · 净额占比 ",delta(r.phase.metrics.flow_ratio)," · 口径 ",m.method||last?.method||"未记录"),
      sub("净额取自导入资料，不能据此识别持仓者或交易意图。")
    ],tag(currency)),panel("基准 ETF 申赎",[
      div("st-metrics st-two",metric("当日净申购",cash(m.etf_flow)),metric("五日累计",cash(m.flow_five))),
      sub("申购 ",num(m.subscription)," · 赎回 ",num(m.redemption)," · ",currency),
      sub("基金申赎单独列示，不摊入成分股成交。")
    ],tag(r.benchmark?.symbol||"未选基准"))),
    panel("筹码与量价",[
      div("st-metrics st-three",metric("筹码价格区间",interval(last),currency+" · 复权"),
        metric("区间迁移",r.phase.metrics.chip_shift||"待核","相比五个交易日前"),
        metric("持有人户数",num(last?.holders,0),row("五日",delta(r.phase.metrics.holder_change)))),
      listing(["日期","原始收盘","复权收盘","成交量 · 股","筹码复权价格区间","户数","成交额","资金净额","资金口径"],bars,d=>[
        d.date,num(d.raw_close),num(d.close),num(d.volume,0),interval(d),num(d.holders,0),num(d.turnover),cash(d.net_flow),d.method||"—"
      ],"没有连续可核日线，请补充交易日历和价格资料。"),
      sub("筹码区间为复权价格上下沿，与旧版 CSV 的筹码占比不同。横线表示未能核实或不适用。")
    ]));
  }

  const labels={identity:"证券身份",bar:"行情",tape:"资金筹码",universe:"样本池",calendar:"日历",flow:"申赎",action:"公司行动"};
  function evidence(r,verifier) {
    function save(ext,data) {
      const url=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
      const filename=["structure",r.demo?"demo":"study",r.identity.id.replace(/[^\w.-]/g,"_"),r.day,r.fingerprint.slice(0,8)].join("-");
      h("a",{href:url,download:filename+"."+ext}).click();
      setTimeout(()=>URL.revokeObjectURL(url),2000);
    }
    const buttons=row(btn("导出 Markdown",()=>save("md",r.markdown)),
      btn("导出 JSON",()=>save("json",r.json_text),"primary"),
      btn("选择报告复核",()=>{verifier.open=true;verifier.querySelector("input").focus()}));
    const lookup=select([["","全部类型"],...[...new Set(r.evidence.map(d=>d.kind))].map(k=>[k,labels[k]||k])],"",
      {"aria-label":"按资料类型查看证据"});
    const data=div("stack");
    function filter() {
      const filtered=r.evidence.filter(d=>!lookup.value||d.kind===lookup.value).reverse();
      data.replaceChildren(listing(["证券 / 市场","类型","资料日","公开 · 北京","采集 · 北京","来源 / 使用范围","版本与原始字段"],
        filtered,d=>[d.id,labels[d.kind]||d.kind,d.date,time(d.known),time(d.collected),[d.source,sub(d.license||"未注明")],
          details("第 "+d.version+" 版",short(d.sha256),h("pre",null,JSON.stringify(d,null,2)))]));
    }
    lookup.onchange=filter;
    filter();
    return stack(panel("研究范围与完整报告",[
      row(tag("V"+r.version),tag(r.demo?"模拟研究":"个人研究","info"),bold(r.identity.symbol),
        "基准 "+(r.benchmark?.symbol||"未指定"),r.strict?"按实际采集":"按首次公开","北京 "+time(r.at)),
      sub("入库时间 ",time(r.imported)," · 入库截止 ",r.vintage?time(r.vintage):"未限定"),
      r.summary.length?div("note",items(r.summary)):null,
      div("st-hashes",[["数据批次",r.revision],["证据指纹",r.evidence_hash],["计算指纹",r.fingerprint]]
        .map(([key,v])=>div("",sub(key),h("code",null,v)))),
      buttons,sub("报告包含本次研究使用的样本和原始资料，个人报告请妥善保管。"),
      details("阅读中文报告",h("pre",null,r.markdown))
    ]),panel("截点证据与来源",data,lookup));
  }

  function verifierBox() {
    const file=input("",{type:"file",accept:".json,application/json","aria-label":"选择市场结构 JSON 报告"});
    const note=h("div",{role:"status"});
    file.onchange=()=>note.replaceChildren();
    const verify=btn("复核 JSON",async()=>{
      const selected=file.files[0];
      const current=()=>file.isConnected&&selected===file.files[0];
      const warn=msg=>note.replaceChildren(div("note caution",msg));
      if(!selected) return warn("请选择此前导出的市场结构 JSON 报告。");
      if(selected.size>6*1024*1024) return warn("超过 6 MiB，请使用 --verify 离线复核。");
      note.replaceChildren(sub("正在按原版数据重算…"));
      let report_text;
      try {report_text=new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer())}
      catch {if(current()) warn("请选择 UTF-8 编码的 JSON 文件。");return}
      if(!current()) return;
      try {
        const res=await api("structure.verify",{report_text});
        if(!current()) return;
        if(!res.verified) return warn("复核未通过，请核对文件。");
        note.replaceChildren(div("note",row(bold("已按原版本重算一致"),res.id,res.day,
          "报告 ",short(res.fingerprint),"批次 ",short(res.revision))));
      } catch(e) {if(current()) warn("报告复核未通过。"+e.message)}
    });
    return details("复核已导出的报告",sub("选择当前模式导出的原始 JSON。复核不改变当前查询。"),row(file,verify),note);
  }

  function study(r,verifier,jump) {
    const labelsForTab=["结构概览","四种假设","逐日演变","广度与板块","资金与筹码","证据与导出"];
    const tabs=div("tabs"),body=div("stack");
    const builders=[()=>overview(r,open),()=>hypotheses(r.phase),()=>timeline(r),
      ()=>environment(r,jump),()=>funds(r),()=>evidence(r,verifier)];
    const buttons=labelsForTab.map((label,index)=>btn(label,()=>open(index)));
    tabs.append(...buttons);
    function open(index) {
      buttons.forEach((button,j)=>{
        button.classList.toggle("active",index===j);
        button.setAttribute("aria-pressed",index===j);
      });
      body.replaceChildren(builders[index]());
      if(tabs.isConnected&&tabs.getBoundingClientRect().top<0) buttons[index].focus();
    }
    open(0);
    const simulated=!r.demo&&r.evidence.some(d=>/模拟|虚构/.test(d.source));
    const meta=div("st-meta",
      row(bold(r.identity.symbol),plain(r.identity.name),sub("基准 ",r.benchmark?.symbol||"未设")),
      row(tag(r.day),sub(r.strict?"按实际采集":"按首次公开"," · 北京 ",time(r.at))));
    return stack(simulated?div("note caution","本批资料含模拟来源，请勿视为真实行情和资金记录。"):null,
      meta,tabs,body,notes("阶段待核事项",r.phase.warnings),notes("样本与资金缺项",r.market.warnings),
      notes("研究范围与限制",r.warnings),
      sub("批次 ",short(r.revision),"。形态假设只用于研究，不参与正式信号。"));
  }

  register("structure",async ctx=>{
    const root=div("structure stack"),verifier=verifierBox();
    const sources=row(template(),btn("前往数据质量",()=>go("quality"),"small"));
    const versions=ctx.demo?{revisions:[]}:await api("structure.list");
    if(!ctx.demo&&!versions.revisions.length) {
      root.append(panel("准备个人结构资料",[
        div("note","下载模板，把模拟内容替换成有权使用的证券身份、交易日历、日线、历史样本池与资金筹码记录。"),
        sub("到数据质量页预览并确认保存完整批次。也可切换到模拟研究，对照突破和回落。"),sources,verifier]));
      return root;
    }
    const q=input(ctx.demo?"PEAK.US":"",{id:"structure-query",maxLength:100,required:true,autocomplete:"off",placeholder:"代码、名称或稳定编号"});
    const benchmark=input(ctx.demo?"MKT.US":"",{id:"structure-benchmark",maxLength:100,autocomplete:"off",placeholder:"同市场 ETF"});
    const day=input(ctx.demo?"2026-06-12":time(new Date()).slice(0,10),{id:"structure-day",required:true,type:"date"});
    const at=input(ctx.demo?"2026-06-13T06:00":time(new Date()).replace(" ","T"),
      {id:"structure-at",type:"datetime-local",required:true,step:1});
    const strict=input("",{id:"structure-strict",type:"checkbox"});
    const revision=select([["","最新可用批次"],...versions.revisions.map(x=>
      [x.revision,time(x.imported)+" · "+x.count+" 条 · "+x.revision.slice(0,12)])],"",{id:"structure-revision"});
    const vintage=input("",{type:"datetime-local",step:1,id:"structure-vintage"});
    const past=ctx.demo?null:details("回看历史批次",div("grid2",
      field("个人资料批次 · 北京时间",revision),field("本机入库截止 · 北京时间",vintage)),
      sub("指定批次须在入库截止时刻前或当时已保存。留空取范围内最新版本。"));
    const alert=h("div",{role:"status",class:"note caution",hidden:true});
    const result=div("stack");
    let seq=0,manualTime=false;
    const calculate=btn("重算结构",run,"primary");
    const presets=[["放量突破","PEAK",11],["假突破","PEAK",12],["缩量回踩","WAVE",11],["洗盘转弱","WAVE",12],["证据冲突","FLAT",12]];
    const demos=ctx.demo?row(...presets.map(([name,symbol,date])=>btn(name,()=>{
      q.value=symbol+".US";
      benchmark.value="MKT.US";
      day.value="2026-06-"+date;
      at.value="2026-06-"+(date+1)+"T06:00";
      manualTime=false;
      strict.checked=false;
      return run();
    },"small"))):null;
    const toolbar=panel("按交易日核对量价与资金",[
      div("st-query",field("证券",q),field("基准 · 可选",benchmark),field("资料日 · 交易所当地",day),
        field("可用截止 · 北京时间",at),calculate),
      ctx.demo?null:sub("美股收盘后回看，请把可用截止设到资料日次日的北京时间 06:00。"),
      div("row between",h("label",{class:"row muted"},strict,"仅用当时已采集的资料"),demos),
      past,verifier,alert
    ],ctx.demo?[tag("模拟行情与样本","info"),template()]:sources);

    function dirty(message) {
      seq++;
      alert.hidden=false;
      alert.textContent=message;
      result.replaceChildren();
    }
    toolbar.addEventListener("input",event=>{
      if(!verifier.contains(event.target)) dirty("条件已变更，请重算结构。");
    });
    at.oninput=()=>{manualTime=true};
    day.onchange=()=>{
      if(!day.value||manualTime) return;
      const date=new Date(day.value+"T00:00:00Z");
      if(ctx.demo) date.setUTCDate(date.getUTCDate()+1);
      if(finite(date.getTime())) at.value=ctx.demo?date.toISOString().slice(0,10)+"T06:00":day.value+"T23:59:59";
    };
    for(const inputBox of [q,benchmark]) {
      inputBox.onkeydown=ev=>{if(ev.key==="Enter"&&!ev.isComposing) calculate.click()};
    }
    async function jump(id) {
      q.value=id;
      q.focus();
      await run();
    }
    async function run() {
      if(past&&!vintage.validity.valid) past.open=true;
      for(const c of [q,benchmark,day,at,vintage]) if(!c.reportValidity()) return;
      if(!q.value.trim()) {q.focus();return}
      const params={q:q.value.trim(),benchmark:benchmark.value.trim(),day:day.value,at:local(at.value),strict:strict.checked};
      if(revision.value) params.revision=revision.value;
      if(vintage.value) params.vintage=local(vintage.value);
      dirty("正在核对量价、样本与阶段假设…");
      const token=seq;
      try {
        const r=await api("structure.run",params);
        if(token!==seq) return;
        result.replaceChildren(study(r,verifier,jump));
        alert.hidden=true;
      } catch(e) {
        if(token!==seq) return;
        alert.textContent=e.message+" 请核对证券、基准、批次和时刻。";
        if(!e.shown) throw e;
      }
    }
    root.append(toolbar,result);
    if(ctx.demo) await run();
    else result.append(div("note","输入证券后重算结构。填写同市场的 ETF 基准可核对样本池与相对强弱。"));
    return root;
  });
})();
