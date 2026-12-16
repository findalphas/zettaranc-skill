(() => {
  "use strict";
  const {register,api,h,btn,field,select,input,table,panel,tag,icon,go,row,div,stack,plain,fmt}=window.Desk;

  const sub=(...children)=>div("sub",...children);
  const bold=value=>h("strong",null,value);
  const details=(title,...parts)=>h("details",null,h("summary",null,title),stack(parts));
  const short=hash=>hash?h("code",{title:hash},hash.slice(0,12)):"—";
  const template=()=>h("a",{href:"/zettaranc-research/data/events-demo.json",download:"events-demo.json"},icon("down",15)," 下载事件模板");
  const empty=text=>div("ev-empty",text);
  const finite=Number.isFinite;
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
  const stamp=value=>value?value.replace("T"," ").replace(/([+-]\d{2}:\d{2})$/," UTC$1"):"待核";
  const step=n=>(n>0?"+":"")+n;
  const num=n=>!finite(n)?"—":n&&(Math.abs(n)<.0001||Math.abs(n)>=1e10)?n.toExponential(4):
    n.toLocaleString("zh-CN",{minimumFractionDigits:2,maximumFractionDigits:6});
  const signed=n=>finite(n)?(n>0?"+":"")+num(n):"—";
  const pct=n=>!finite(n)?"—":(n>0?"+":"")+(n&&Math.abs(n)<.00005?num(n*100):fmt(n*100))+"%";
  const delta=n=>plain(pct(n),n>0?"positive":n<0?"negative":"");
  const metric=(label,value,small)=>div("ev-metric",sub(label),bold(value),small?sub(small):null);
  const roles={release:"首发",repost:"转载",revision:"修订",withdrawn:"撤回"};
  const labels={event:"披露",expectation:"预期",identity:"身份",bar:"日线",calendar:"日历",action:"公司行动"};
  const status=e=>tag(e.status_label,e.status==="withdrawn"?"bad":e.status==="revised"?"warn":"");
  const items=lines=>h("ul",null,lines.map(line=>h("li",null,line)));
  const phase=(e,n)=>e.window.points.find(p=>p.offset===n);
  function notes(title,lines) {
    const unique=[...new Set(lines.filter(Boolean))];
    return unique.length?div("note caution",details(title+" · "+unique.length,items(unique))):null;
  }

  function rows(columns,data,render,hint="当前截点没有可见记录。") {
    if(!data.length) return empty(hint);
    const box=div("stack"),size=12;
    function paint(i) {
      const end=Math.min(i+size,data.length);
      const grid=table(columns,data.slice(i,end).map(render));
      grid.tabIndex=0;
      grid.setAttribute("aria-label",columns.join("、"));
      box.replaceChildren(grid);
      if(data.length<=size) return;
      const prev=btn("上一页",()=>paint(i-size),"small"),next=btn("下一页",()=>paint(end),"small");
      prev.disabled=!i;
      next.disabled=end===data.length;
      box.append(div("row end",prev,sub((i+1)+"–"+end+" / "+data.length),next));
    }
    paint(0);
    return box;
  }

  function svg(name,attrs,text) {
    const node=document.createElementNS("http://www.w3.org/2000/svg",name);
    for(const [key,val] of Object.entries(attrs)) node.setAttribute(key,val);
    if(text!=null) node.textContent=text;
    return node;
  }

  // 负期的区间变化以早先价格为分母。图上两侧统一除以各自基线，缺值断线。
  function chart(r,e) {
    const pts=e.window.points,base=phase(e,0);
    if(!base?.date) return empty("尚无法确定披露前的基线收盘。请核查交易日历和首发时刻。");
    const lines=[[r.identity.symbol,"adjusted","#087768"]];
    if(r.benchmark) lines.push([r.benchmark.symbol,"benchmark","#6275b2"]);
    const series=lines.map(([label,key,color])=>({
      label,color,values:pts.map(p=>p[key]>0&&base[key]>0?100*(p[key]/base[key]):null)
    }));
    const values=series.flatMap(s=>s.values).filter(finite);
    if(!values.length) return empty("缺少基线复权价，不能计算相对走势。");
    const min=Math.min(...values),max=Math.max(...values);
    // 网格以 100 为中心刻度，范围允许不对称。小窗口的走势也用同一条基线比较。
    const span=Math.max(max-min,.4),unit=10**Math.floor(Math.log10(span/4));
    const tick=max===min?1:[1,2,2.5,5,10].find(n=>n*unit>=span/4)*unit;
    const below=max===min?2:Math.ceil((100-min)/tick);
    const above=max===min?2:Math.ceil((max-100)/tick);
    const lo=Math.max(0,100-(below+.15)*tick),hi=100+(above+.15)*tick;
    const x=k=>63+(k+5)*43.6,y=v=>170-(v-lo)/(hi-lo)*146;
    const plot=svg("svg",{viewBox:"0 0 524 207",class:"ev-plot",role:"img",
      "aria-label":"事件前后复权价格。两个序列各自以基线为 100，缺项断开。可切到价格窗口查阅各期原始数值。"});
    plot.append(svg("rect",{x:x(0),y:10,width:x(5)-x(0),height:164,fill:"#f1f7f6",rx:4}));
    for(let i=-below;i<=above;i++) {
      const v=100+tick*i;
      if(v<0) continue;
      plot.append(svg("line",{x1:x(-5),x2:x(5),y1:y(v),y2:y(v),stroke:i?"#dfe8e9":"#a7beb8"}),
        svg("text",{x:x(-5)-9,y:y(v)+4,"text-anchor":"end"},v>=1e5?v.toExponential(0):Number(v.toPrecision(5))));
    }
    plot.append(svg("line",{x1:x(0),x2:x(0),y1:10,y2:174,stroke:"#64958b","stroke-dasharray":"4 4"}));
    for(const p of pts) {
      plot.append(svg("text",{x:x(p.offset),y:196,"text-anchor":"middle"},p.offset?step(p.offset):"基线"));
    }
    for(const [i,s] of series.entries()) {
      let last=null;
      pts.forEach((p,j)=>{
        const val=s.values[j];
        if(!finite(val)) {last=null;return}
        const cx=x(p.offset),cy=y(val);
        if(last) plot.append(svg("line",{x1:last.cx,x2:cx,y1:last.cy,y2:cy,stroke:s.color,
          "stroke-width":i?2:2.7,"stroke-dasharray":i?"6 4":"none"}));
        last={cx,cy};
      });
      pts.forEach((p,j)=>{
        if(!finite(s.values[j])) return;
        const cx=x(p.offset),cy=y(s.values[j]);
        plot.append(svg("circle",{cx,cy,r:i?3:4.7,fill:s.color,stroke:"#fff","stroke-width":1.2}));
      });
    }

    const guide=svg("line",{y1:10,y2:174,x1:x(0),x2:x(0),stroke:"#789291",opacity:0});
    const readout=div("ev-readout");
    plot.append(guide);
    function inspect(j,active) {
      const p=pts[j];
      guide.setAttribute("x1",x(p.offset));
      guide.setAttribute("x2",x(p.offset));
      guide.setAttribute("opacity",active ? .55 : 0);
      readout.replaceChildren(bold(p.offset?"第 "+step(p.offset)+" 日":"基线"),
        plain(p.date||"日期待核"),...series.map(s=>row(plain(s.label),bold(finite(s.values[j])?fmt(s.values[j]):"—"))));
    }
    pts.forEach((p,i)=>{
      const left=i?(x(p.offset)+x(pts[i-1].offset))/2:52;
      const right=i===pts.length-1?514:(x(p.offset)+x(pts[i+1].offset))/2;
      const area=svg("rect",{x:left,y:8,width:right-left,height:194,fill:"transparent"});
      area.addEventListener("pointerenter",()=>inspect(i,true));
      area.addEventListener("click",()=>inspect(i,true));
      plot.append(area);
    });
    const reset=()=>inspect(pts.indexOf(base),false);
    reset();
    plot.addEventListener("pointerleave",ev=>{if(ev.pointerType==="mouse") reset()});
    const legend=series.map((s,i)=>row(plain("","ev-key"+(i?" ev-dashed":"")),s.label,
      s.values.every(n=>n===null)?sub("缺基线"):null));
    return div("ev-chart",div("row ev-legend",legend),plot,readout,
      sub("复权收盘 · 基线 = 100。横轴为交易日，阴影标出反应期。连线只连接所列观察点。"));
  }

  function pathPanel(r,e) {
    const paths=[[-5,"披露前 5 日"],[1,"首个反应日"],[3,"至第 3 日"],[5,"至第 5 日"]];
    return panel("事件前后走势",[
      div("ev-metrics ev-four",paths.map(([i,name])=>metric(name,delta(phase(e,i)?.change)))),
      chart(r,e)
    ],sub("基线收盘 ",e.window.base_day||"待核"));
  }

  function overview(r,e,open) {
    const expected=e.expectations.filter(x=>x.eligible);
    const recent=expected.slice(-3);
    const published=e.release;
    const initial=tag("首发","info");
    const revision=e.latest?.role==="revision"?e.latest:null;
    function record(label,data,val,current=false) {
      return div("ev-record"+(current?" ev-anchor":""),
        div("ev-point"),div("",row(label,sub(time(data.known))),sub(data.source)),bold(num(val)));
    }
    const history=panel("预期与首发",[
      row(bold(e.metric),sub(e.unit)),
      div("ev-metrics ev-three",metric("披露前预期",num(e.baseline?.value)),
        metric("首次披露",num(e.actual)),metric("相对预期差",pct(e.surprise))),
      row(tag(e.verdict,"info"),sub("差额 ",signed(e.gap)," · 预期修订 ",signed(e.expectation_change))),
      sub("最近可比预期与首发 · 北京时间"),
      div("ev-trail",recent.length?recent.map(p=>record(p.known===e.baseline?.known?"基准预期":"预期",p,p.value)):
        empty("未取得可用的披露前预期。"),
        record(initial,published,e.actual,true)),
      revision?div("note caution","后续修订 · ",revision.metric," ",bold(num(revision.actual))," ",revision.unit,
        "。首发差额保留原值。"):null,
      e.status==="withdrawn"?div("note caution","本事件已撤回，首发数据仅供回看。"):null,
      btn("查看全部披露与预期",()=>open(2),"text")
    ],tag(e.window.session_label));
    return stack(div("ev-overview",pathPanel(r,e),history),
      panel("首发事实与价格反应",[div("",bold(published.headline),div("",published.detail)),
        e.signals.length?div("note",items(e.signals)):null,
        e.counter.length?div("note caution",bold("还需排除"),items(e.counter)):null,
        row(btn("查看关联与反证",()=>open(4),"small"),
          sub("明示关联 ",e.related.length," 项 · 窗口重叠 ",e.overlaps.length," 项"))]));
  }

  function eventList(events,choose) {
    return panel("按首发时间查看",[
      sub("点击标题打开事件概览。同一事件的转载和后续修订只在首发条目内计数。"),
      rows(["首发 · 北京","类别 / 时段","事件","状态","预期差","前 5 日","首日","至第 5 日"],events,e=>[
        time(e.release.known),[e.label,sub(e.window.session_label)],
        [btn(e.headline,()=>choose(e.event),"text"),sub(e.event," · 转载 ",e.reposts," · 修订 ",e.revisions)],
        status(e),[e.verdict,sub(pct(e.surprise))],...[-5,1,5].map(i=>delta(phase(e,i)?.change))])
    ]);
  }

  function records(e) {
    return stack(panel("披露时间线",[
      row(bold(e.release.headline),status(e),sub("转载 ",e.reposts," 次 · 修订或撤回 ",e.revisions," 次")),
      rows(["公开 · 北京","记录","标题与原始说明","数值与口径","来源与采集时间 · 北京"],e.disclosures,d=>[
        time(d.known),tag(roles[d.role],d.role==="release"?"info":d.role==="withdrawn"?"bad":""),
        [bold(d.headline),sub(d.detail)],[num(d.actual),sub(d.metric," · ",d.unit)],
        [d.source,sub(time(d.collected))]]),
      sub("所有披露保留原出处。修订与撤回只更新当前状态，转载不算新的独立首发。")
    ],sub("交易所当地 ",stamp(e.window.local_time))),
    panel("披露前预期的选择",[
      div("ev-metrics ev-four",metric("基准预期",num(e.baseline?.value),e.unit),
        metric("末两次预期之差",signed(e.expectation_change)),metric("首次披露",num(e.actual)),
        metric("首发减预期",signed(e.gap),pct(e.surprise))),
      row(tag(e.verdict,"info"),sub(e.metric," · ",e.unit," · ",
        {higher:"数值越高越有利",lower:"数值越低越有利",neutral:"不判断方向"}[e.direction])),
      rows(["公开 · 北京","指标及单位","预期","基准资格","来源与采集时间 · 北京"],e.expectations,d=>[
        time(d.known),[d.metric,sub(d.unit)],num(d.value),
        [tag(!d.eligible?"未纳入":d.known===e.baseline?.known?"基准预期":"可比历史",d.eligible?"good":"warn"),sub(d.reason)],
        [d.source,sub(time(d.collected))]],"无可见预期，数值留空。"),
      sub("基准只核对首发前最后一版，口径不符或数值缺失时不回填。同刻及事后的更新单独保留。")
    ]));
  }

  function prices(r,e) {
    const w=e.window;
    return stack(pathPanel(r,e),
      panel("窗口逐点核对",[
        row(bold(r.identity.symbol),sub("原始与复权收盘 · "+r.identity.currency),
          r.benchmark?tag("基准 "+r.benchmark.symbol,"info"):tag("未设基准")),
        rows(["交易日偏移","日期","原始收盘","复权收盘","区间涨跌","基准原始","基准复权","基准涨跌","差值 · 百分点","说明"],
          w.points,p=>[p.offset?step(p.offset):"基线",p.date||"—",num(p.close),num(p.adjusted),delta(p.change),
            num(p.benchmark_close),num(p.benchmark),delta(p.benchmark_change),signed(finite(p.excess)?p.excess*100:null),sub(p.reason||"—")]),
        sub("负期从对应收盘算到基线，正期从基线算到对应收盘。差值为标的涨跌幅减基准涨跌幅。横线代表缺项或不适用。"),
        w.warnings.length?div("note caution",items(w.warnings)):null
      ],tag(w.session_label,"info")));
  }

  function reviewEvidence(e,events,choose) {
    const all=new Map(events.map(m=>[m.event,m]));
    const links=(title,keys,hint)=>panel(title,keys.length?
      rows(["事件与类型","首发 · 北京","时段与状态"],keys,key=>{
        const target=all.get(key);
        if(!target) return [key,"—","待核"];
        return [[btn(target.headline,()=>choose(key),"text"),sub(key," · ",target.label)],
          time(target.release.known),row(target.window.session_label,status(target))];
      }):empty(hint));
    return stack(div("grid2",
      panel("可观察的证据",e.signals.length?items(e.signals):empty("未见足够的可比证据。")),
      panel("替代解释与反证",e.counter.length?items(e.counter):empty("替代解释尚待补充。"))),
      links("明确关联的事件",e.related,"当前资料未标记其他关联事件。"),
      links("观察窗口内的其他事件",e.overlaps,"当前窗口未见其他首发，仍需排查未收录的因素。"),
      sub("同期事件、行业变化和流动性都可能影响价格。单次走势无法证明市场已提前获知消息。"));
  }

  function evidence(r,verifier) {
    function save(ext,data) {
      const url=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
      const filename=["events",r.demo?"demo":"study",r.identity.id.replace(/[^\w.-]/g,"_"),r.day,r.fingerprint.slice(0,8)].join("-");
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
      data.replaceChildren(rows(["证券 / 市场","类型 / 事件","资料日","公开 · 北京","采集 · 北京","来源 / 使用范围","版本与原始字段"],
        filtered,d=>[d.id,[labels[d.kind]||d.kind,sub(d.event||"",d.role?" · "+roles[d.role]:"")],
          d.date,time(d.known),time(d.collected),[d.source,sub(d.license||"未注明")],
          details("第 "+d.version+" 版",short(d.sha256),h("pre",null,JSON.stringify(d,null,2)))]));
    }
    lookup.onchange=filter;
    filter();
    return stack(panel("研究范围与完整报告",[
      row(tag("V"+r.version),tag(r.demo?"模拟研究":"个人研究","info"),bold(r.identity.symbol),
        "基准 "+(r.benchmark?.symbol||"未指定"),r.strict?"按实际采集":"按首次公开","北京 "+time(r.at)),
      sub("入库时间 ",time(r.imported)," · 入库截止 ",r.vintage?time(r.vintage):"未限定"),
      r.summary.length?div("note",items(r.summary)):null,
      div("ev-hashes",[["数据批次",r.revision],["证据指纹",r.evidence_hash],["计算指纹",r.fingerprint]]
        .map(([key,v])=>div("",sub(key),h("code",null,v)))),
      buttons,sub("报告包含本次查询的全部事件。切换类别和事件只改变屏幕显示。个人报告含本机资料，请妥善保管。"),
      details("阅读中文报告",h("pre",null,r.markdown))
    ]),panel("截点证据与来源",data,lookup));
  }

  function verifierBox() {
    const file=input("",{type:"file",accept:".json,application/json","aria-label":"选择事件 JSON 报告"});
    const note=h("div",{role:"status"});
    file.onchange=()=>note.replaceChildren();
    const verify=btn("复核 JSON",async()=>{
      const selected=file.files[0];
      const current=()=>file.isConnected&&selected===file.files[0];
      const warn=msg=>note.replaceChildren(div("note caution",msg));
      if(!selected) return warn("请选择此前导出的事件 JSON 报告。");
      if(selected.size>6*1024*1024) return warn("超过 6 MiB，请使用 --verify 离线复核。");
      note.replaceChildren(sub("正在按原版数据重算…"));
      let report_text;
      try {report_text=new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer())}
      catch {if(current()) warn("请选择 UTF-8 编码的 JSON 文件。");return}
      if(!current()) return;
      try {
        const res=await api("events.verify",{report_text});
        if(!current()) return;
        if(!res.verified) return warn("复核未通过，请核对文件。");
        note.replaceChildren(div("note",row(bold("已按原版本重算一致"),res.id,res.day,
          "报告 ",short(res.fingerprint),"批次 ",short(res.revision))));
      } catch(e) {if(current()) warn("报告复核未通过。"+e.message)}
    });
    return details("复核已导出的报告",sub("选择当前模式导出的原始 JSON。复核不改变当前查询。"),row(file,verify),note);
  }

  function study(r,verifier) {
    const labelsForTab=["事件概览","事件列表","披露与预期","价格窗口","关联与反证","证据与导出"];
    const tabs=div("tabs"),body=div("stack"),meta=div("row ev-meta");
    const buttons=labelsForTab.map((label,index)=>btn(label,()=>open(index)));
    tabs.append(...buttons);
    const groups=new Map(r.events.map(e=>[e.category,e.label]));
    const category=select([["","全部类别"],...groups],"",{id:"events-category","aria-label":"事件类别"});
    const pick=select([],null,{id:"events-pick","aria-label":"选择事件"});
    const count=h("strong");
    const picker=div("ev-picker",row(bold(r.identity.symbol),count),category,pick);
    let index=0,filtered=[];
    function open(i) {
      index=i;
      buttons.forEach((button,j)=>{
        button.classList.toggle("active",i===j);
        button.setAttribute("aria-pressed",i===j);
      });
      const e=filtered.find(item=>item.event===pick.value);
      meta.hidden=!e||i===1||i===5;
      if(i===5) return body.replaceChildren(evidence(r,verifier));
      if(!e) return body.replaceChildren(empty("没有可核对的首发记录。可调整资料日或可用截止，或在证据与导出查看现有资料。"));
      if(i===1) return body.replaceChildren(eventList(filtered,choose));
      const w=e.window;
      meta.replaceChildren(tag(e.label,"info"),status(e),bold(e.release.headline),
        sub("首发 · 交易所当地 ",stamp(w.local_time)),tag(w.session_label),
        sub("转载 ",e.reposts," · 修订或撤回 ",e.revisions));
      const contents=i===0?overview(r,e,open):i===2?records(e):i===3?prices(r,e):reviewEvidence(e,r.events,choose);
      body.replaceChildren(contents,...[notes("事件待核事项",[...e.warnings,...(i===3?[]:w.warnings)])].filter(Boolean));
    }
    function refresh(id) {
      filtered=r.events.filter(e=>!category.value||e.category===category.value);
      count.textContent=filtered.length+" 个事件";
      pick.replaceChildren(...filtered.map(e=>h("option",{value:e.event},
        [e.event,e.release.date,e.label,e.release.headline].join(" · "))));
      if(filtered.some(e=>e.event===id)) pick.value=id;
      open(index);
    }
    function choose(id) {
      if(!filtered.some(e=>e.event===id)) category.value="";
      index=0;
      refresh(id);
      buttons[0].focus();
    }
    category.onchange=()=>refresh(pick.value);
    pick.onchange=()=>open(index===1||index===5?0:index);
    const focus=r.demo?(r.identity.id==="NOVA"?"E1":"E2"):null;
    if(r.pending.includes(focus)) index=1;
    refresh(focus);
    if(!r.events.length) {
      picker.hidden=true;
      buttons.forEach((b,i)=>{b.disabled=i!==5});
      open(5);
    }
    const simulated=!r.demo&&r.evidence.some(d=>/模拟|虚构/.test(d.source));
    const pending=r.pending.length?div("note caution",bold("待核首发 · "+r.pending.length+" 项"),
      "　",r.pending.slice(0,8).join("、"),r.pending.length>8?" 等。":"。",
      "当前条件下未取得原始首发，未用转载或预期代替。"):null;
    return stack(simulated?div("note caution","本批资料含模拟来源，请勿视为真实披露或价格。"):null,pending,
      picker,div("row between",tabs,sub(r.strict?"按实际采集":"按首次公开"," · 北京 ",time(r.at))),
      meta,body,notes("查询范围与缺项",r.warnings),
      sub("资料日 ",r.day," · 批次 ",short(r.revision),"。模拟案例只用于演练，不参与正式信号。"));
  }

  register("events",async ctx=>{
    const root=div("events stack"),verifier=verifierBox();
    const sources=row(template(),btn("前往数据质量",()=>go("quality"),"small"));
    const versions=ctx.demo?{revisions:[]}:await api("events.list");
    if(!ctx.demo&&!versions.revisions.length) {
      root.append(panel("准备个人事件资料",[
        div("note","下载模板，把模拟内容替换成有权使用的证券身份、事件首发与转载、历次预期、交易日历和行情。"),
        sub("到数据质量页预览并确认保存完整批次。也可切换到模拟研究，比较盘前和盘后消息。"),sources,verifier]));
      return root;
    }
    const q=input(ctx.demo?"NOVA.US":"",{id:"events-query",maxLength:100,required:true,autocomplete:"off",placeholder:"代码、名称或稳定编号"});
    const benchmark=input(ctx.demo?"BASE.US":"",{id:"events-benchmark",maxLength:100,autocomplete:"off",placeholder:"同市场证券"});
    const day=input(ctx.demo?"2026-06-12":time(new Date()).slice(0,10),{id:"events-day",required:true,type:"date"});
    const at=input(ctx.demo?"2026-06-13T06:00":time(new Date()).replace(" ","T"),
      {id:"events-at",type:"datetime-local",required:true,step:1});
    const strict=input("",{id:"events-strict",type:"checkbox"});
    const revision=select([["","最新可用批次"],...versions.revisions.map(x=>
      [x.revision,time(x.imported)+" · "+x.count+" 条 · "+x.revision.slice(0,12)])],"",{id:"events-revision"});
    const vintage=input("",{type:"datetime-local",step:1,id:"events-vintage"});
    const past=ctx.demo?null:details("回看历史批次",div("grid2",
      field("个人资料批次 · 北京时间",revision),field("本机入库截止 · 北京时间",vintage)),
      sub("指定批次须在入库截止时刻前或当时已保存。留空取范围内最新版本。"));
    const alert=h("div",{role:"status",class:"note caution",hidden:true});
    const result=div("stack");
    let seq=0,manualTime=false;
    const calculate=btn("重算事件",run,"primary");
    const demos=ctx.demo?row(...[["盘后业绩反转","NOVA.US"],["盘前再融资","ORBIT.US"],["首发截点","NOVA.US",true]]
      .map(([name,symbol,early])=>btn(name,()=>{
        q.value=symbol;
        benchmark.value="BASE.US";
        day.value=early?"2026-06-03":"2026-06-12";
        at.value=early?"2026-06-04T04:20":"2026-06-13T06:00";
        manualTime=!!early;
        strict.checked=false;
        return run();
      },"small"))):null;
    const toolbar=panel("按披露时点回看",[
      div("ev-query",field("证券",q),field("基准 · 可选",benchmark),field("资料日 · 交易所当地",day),
        field("可用截止 · 北京时间",at),calculate),
      div("row between",h("label",{class:"row muted"},strict,"仅用当时已采集的资料"),demos),
      past,verifier,alert
    ],ctx.demo?[tag("模拟事件与行情","info"),template()]:sources);

    function dirty(message) {
      seq++;
      alert.hidden=false;
      alert.textContent=message;
      result.replaceChildren();
    }
    toolbar.addEventListener("input",event=>{
      if(!verifier.contains(event.target)) dirty("条件已变更，请重算事件。");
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
    async function run() {
      if(past&&!vintage.validity.valid) past.open=true;
      for(const c of [q,benchmark,day,at,vintage]) if(!c.reportValidity()) return;
      if(!q.value.trim()) {q.focus();return}
      const params={q:q.value.trim(),benchmark:benchmark.value.trim(),day:day.value,at:local(at.value),strict:strict.checked};
      if(revision.value) params.revision=revision.value;
      if(vintage.value) params.vintage=local(vintage.value);
      dirty("正在核对首发、预期与价格…");
      const token=seq;
      try {
        const r=await api("events.run",params);
        if(token!==seq) return;
        result.replaceChildren(study(r,verifier));
        alert.hidden=true;
      } catch(e) {
        if(token!==seq) return;
        alert.textContent=e.message+" 请核对证券、基准、批次和时刻。";
        if(!e.shown) throw e;
      }
    }
    root.append(toolbar,result);
    if(ctx.demo) await run();
    else result.append(div("note","输入证券后重算事件。若要对照大盘，请填写同市场的基准代码。"));
    return root;
  });
})();
