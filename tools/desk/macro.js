(() => {
  "use strict";
  const {register,api,h,btn,field,select,input,panel,tag,icon,go,row,div,stack,plain}=window.Desk;
  const {sub,bold,details,short,time,local,listing,downloads,verifierBox}=window.Desk.reportTools;
  const list=lines=>h("ul",null,lines.map(t=>h("li",null,t)));
  const release={first:"首发",revision:"修订",withdrawn:"撤回"};
  const counts=[["support","支持","up"],["pressure","承压","down"],["neutral","持平","flat"],["missing","待核","unknown"]];
  const tone=s=>["偏支持","支持"].includes(s)?"good":["偏承压","承压"].includes(s)?"bad":
    s==="方向冲突"?"warn":s==="资料不足"?"":"info";
  const state=s=>tag(s,tone(s));
  const effect=n=>n===1?tag("支持","good"):n===-1?tag("承压","bad"):n===0?tag("持平","info"):tag("待核");
  const number=value=>Number.isFinite(value)?value.toLocaleString("zh-CN",{maximumSignificantDigits:15}):"—";
  const amount=(value,unit)=>value==null?"—":number(value)+" "+unit;
  const delta=f=>f.delta==null?"—":(f.delta>0?"+":"")+amount(f.delta,["%","％"].includes(f.unit)?"个百分点":f.unit);
  const pair=(a,b)=>row(state(a),icon("right",14),state(b));

  function balance(d) {
    return div("mc-balance",counts.map(([key,name,css])=>
      div("mc-"+css,plain(name),bold(d[key]))));
  }

  function overview(r,open) {
    const first=new Map(r.first.factors.map(f=>[f.metric,f]));
    const spans=new Set(r.latest.factors.map(f=>f.previous_date+"~"+f.date));
    const matrix=div("mc-matrix",
      div("mc-line mc-head",["宏观维度","首次公布","截至当时","较上期","影响"].map(v=>plain(v))),
      r.latest.factors.map(f=>{
        const a=first.get(f.metric);
        const revised=a.sha256!==f.sha256||a.previous_sha256!==f.previous_sha256;
        const cell=(name,s)=>div("",plain(name,"mc-label"),s);
        return div("mc-line"+(revised?" mc-change":""),
          div("mc-dimension",bold(f.label),sub(f.name||"未见指标"),
            spans.size>1?sub(f.previous_date||"未知"," → ",f.date||"未知"):null),
          cell("首次公布",amount(a.value,a.unit)),
          cell("截至当时",bold(amount(f.value,f.unit))),
          cell("较上期",delta(f)),cell("影响",effect(f.signal)));
      }));
    const revised=r.revisions.length?"版本变化涉及"+r.revisions.join("、")+"。":"当前截点未见两种口径的版本差异。";
    return stack(div("mc-overview",
      panel("五项指标对照",[
        spans.size>1?div("note caution","各项观测期未对齐。请分别检查起止日期，避免把跨期变化读作同一天的变化。"):null,
        matrix,sub("较上期按可见最新版相减，百分数之差按百分点读。横线表示缺值或不可比。"),
        row(btn("逐项核对首发与修订",()=>open(1),"text"),sub(revised))
      ],tag(spans.size===1&&r.latest.factors[0].date?"观测至 "+r.latest.factors[0].date:"与前一期比较")),
      panel("市场状态",[
        div("mc-compare",div("",sub("仅用首发"),bold(r.first.status)),icon("right",20),
          div("",sub("采用可见最新版"),h("strong",{class:tone(r.latest.status)},r.latest.status))),
        balance(r.latest),
        div("mc-transition",bold("与前一截点比较"),h("p",null,r.transition)),
        btn("查看逐日演变",()=>open(2),"text")
      ],tag("研究假设"))),
      panel("哪些判断需要重看",[
        list(r.impact),sub("暴露方向来自导入的假设。请结合实际业务、估值与量价证据另行验证。")
      ],btn("核对风格与行业",()=>open(3),"small")));
  }

  function comparison(r) {
    const byMetric=new Map(r.first.factors.map(f=>[f.metric,f]));
    const rows=r.latest.factors.map(f=>{
      const a=byMetric.get(f.metric);
      const changed=a.sha256!==f.sha256||a.previous_sha256!==f.previous_sha256;
      const detail=(title,x)=>div("mc-edition",div("row between",bold(title),effect(x.signal)),
        div("mc-values",
          div("",sub("前一期 · ",x.previous_date||"未知"),bold(amount(x.previous,x.previous_unit)),
            sub(x.previous_name||"—"," · ",release[x.previous_release]||"未见")),
          div("",sub("当期 · ",x.date||"未知"),bold(amount(x.value,x.unit)),
            sub(x.name||"—"," · ",release[x.release]||"未见")),
          div("",sub("原单位变化"),bold(delta(x)),sub(x.direction===1?"上升偏支持":x.direction===-1?"下降偏支持":"方向待核"))),
        div("",x.reason),
        details("披露时间与证据",sub("前一期 · 北京 ",time(x.previous_known)," · ",short(x.previous_sha256)),
          sub("当期 · 北京 ",time(x.known)," · ",short(x.sha256))));
      return panel(f.label+" · "+(f.name||"暂无观测"),div("grid2",detail("首次公布",a),detail("可见最新版",f)),
        changed?tag("版本有变化","warn"):pair(effectName(a.signal),effectName(f.signal)));
    });
    return stack(div("note","两列使用同一可用截止。左侧只看首次公布的版本，右侧纳入当时已知的修订或撤回。两期数据都可能调整。"),rows);
  }
  const effectName=n=>n===1?"支持":n===-1?"承压":n===0?"持平":"待核";

  function history(r) {
    return panel("各截点当时的判断",[
      sub("从早到晚逐次还原。首发与可见最新版并排显示，四项计数按当时的可见最新版统计。"),
      div("mc-history",r.history.map(p=>div("mc-step",
        div("",bold(p.date),sub("北京 ",time(p.at))),
        div("",sub("首发 → 可见版"),pair(p.first,p.latest)),
        balance(p),div("mc-explain",p.transition)))),
      sub("每个截点都按当时的可见记录重算。资料不足时，先排查缺报、时差和采集延迟。")
    ],tag(r.history.length+" 个截点"));
  }

  function exposures(r) {
    if(!r.exposures.length) return panel("风格与行业",div("note caution",
      "截点内没有可用的暴露假设。请在数据质量页补充面板对应的市场、风格、行业及方向。"));
    const filter=select([["","全部市场"],...new Set(r.exposures.map(e=>e.market))],"",{"aria-label":"筛选市场"});
    const host=div("stack");
    function draw() {
      const entries=r.exposures.filter(e=>!filter.value||filter.value===e.market);
      const judgment=(label,d)=>div("mc-edition",div("row between",bold(label),state(d.status)),
        ...[["supports","支持"],["pressures","承压"],["neutral","持平"],["missing","待核"]]
          .filter(([k])=>d[k].length).map(([k,title])=>row(plain(title,"muted"),d[k].join("、"))),
        div("mc-transition",d.review));
      host.replaceChildren(...entries.map(e=>panel([e.market,e.style,e.sector].join(" · "),[
        row(bold("原假设"),e.thesis),
        row(r.latest.factors.map(f=>tag(f.label+" "+({1:"同向","-1":"反向",0:"不计"})[e.weights[f.metric]]))),
        div("grid2",judgment("首次公布",e.first),judgment("可见最新版",e.latest))
      ],pair(e.first.status,e.latest.status))));
    }
    filter.onchange=draw;
    draw();
    return stack(panel("跨市场假设",[
      row(tag("生效日 "+r.exposure_date),r.exposures.length+" 项",filter),
      sub("同向和反向指原假设与该维度对风险环境的影响方向。未纳入的维度不参与复核。")
    ]),host);
  }

  function evidence(r,verifier) {
    const lookup=select([["","全部资料"],...r.latest.factors.map(f=>[f.metric,f.label]),["exposure","风格与行业"]],"",
      {"aria-label":"按维度查看证据"});
    const evidenceRows=div("stack");
    function filter() {
      const rows=r.evidence.filter(d=>!lookup.value||(d.metric||d.kind)===lookup.value).reverse();
      evidenceRows.replaceChildren(listing(["观测或生效日","指标 / 暴露","本版内容","公开 · 北京","采集 · 北京","来源 / 使用范围","原始记录"],
        rows,d=>[d.date,d.name||"风格与行业",
          d.kind==="macro"?[amount(d.value,d.unit),sub(release[d.release])]:d.members.length+" 项",
          time(d.known),time(d.collected),[d.source,sub(d.license||"未注明")],
          details("第 "+d.version+" 版",short(d.sha256),h("pre",null,JSON.stringify(d,null,2)))]));
    }
    lookup.onchange=filter;
    filter();
    return stack(panel("研究报告",[
      row(tag("V"+r.version),bold(r.panel),"资料日 "+r.day,"截止 · 北京 "+time(r.at)),
      sub("入库时间 ",time(r.imported)," · 入库截止 ",r.vintage?time(r.vintage):"未限定"),
      div("note",list(r.summary)),
      div("mc-hashes",[["数据批次",r.revision],["证据指纹",r.evidence_hash],["计算指纹",r.fingerprint]]
        .map(([label,v])=>div("",sub(label),h("code",null,v)))),
      downloads("macro",r.panel,r,verifier),sub("报告包含原始证据。个人研究文件请留在本机。"),
      details("阅读中文报告",h("pre",null,r.markdown))
    ]),panel("纪要对照",r.reading.length?[
      sub("用于查考方法，段落不参与状态计算。"),
      div("grid2",r.reading.map(n=>h("a",{href:"/reader/pages/"+n.note+".html#"+n.anchor,
        target:"_blank",rel:"noopener"},n.note+" · "+n.anchor+"　"+n.topic+" ↗")))
    ]:sub("当前资料范围或严格模式下未列出可回查的纪要。")),
    panel("报告所用原始证据",evidenceRows,lookup));
  }

  function report(r,verifier) {
    const tabs=div("tabs"),body=div("stack");
    const sections=[["状态总览",()=>overview(r,open)],["首发与修订",()=>comparison(r)],
      ["逐日演变",()=>history(r)],["风格与行业",()=>exposures(r)],["证据与导出",()=>evidence(r,verifier)]];
    const buttons=sections.map(([label],i)=>btn(label,()=>open(i)));
    tabs.append(...buttons);
    function open(i) {
      buttons.forEach((b,n)=>{
        b.classList.toggle("active",n===i);
        b.setAttribute("aria-pressed",String(n===i));
      });
      body.replaceChildren(sections[i][1]());
      if(tabs.isConnected&&!tabs.contains(document.activeElement)) buttons[i].focus();
    }
    open(0);
    return stack(!r.demo&&r.evidence.some(d=>/模拟|虚构/.test(d.source))?
      div("note caution","资料包含模拟来源，仅供练习。"):null,
      div("row between",tabs,row(bold(r.panel),sub(r.strict?"按实际采集":"按公开时刻"," · 北京 ",time(r.at)))),
      body,r.warnings.length?div("note caution",details("研究限制与待核事项 · "+r.warnings.length,list(r.warnings))):null,
      sub("批次 ",short(r.revision),"。宏观状态用于复核原有假设，不参与正式交易信号。"));
  }

  register("macro",async ctx=>{
    const root=div("macro stack"),verifier=verifierBox("macro","宏观");
    const template=h("a",{href:"/zettaranc-research/data/macro-demo.json",download:"macro-demo.json"},
      icon("down",15)," 下载宏观模板");
    const versions=ctx.demo?{revisions:[]}:await api("macro.list");
    const sources=row(template,btn("前往数据质量",()=>go("quality"),"small"));
    if(!ctx.demo&&!versions.revisions.length) {
      root.append(panel("准备个人宏观资料",[
        div("note","下载模板，将模拟内容替换为有权使用的指标原值、披露和采集时间，以及风格与行业假设。"),
        sub("在数据质量页预览并保存完整批次，再回来填写面板编号。也可以切换到模拟研究，比较首发和修订。"),sources,verifier]));
      return root;
    }
    const now=time(new Date());
    const q=input(ctx.demo?"GLOBAL":"",{id:"macro-query",maxLength:80,required:true,autocomplete:"off",placeholder:"例如 GLOBAL"});
    const day=input(ctx.demo?"2026-06-12":now.slice(0,10),{id:"macro-day",required:true,type:"date"});
    const at=input(ctx.demo?"2026-06-12T23:00":now.replace(" ","T"),
      {id:"macro-at",type:"datetime-local",required:true,step:1});
    const strict=input("",{id:"macro-strict",type:"checkbox"});
    const revision=select([["","最新可用批次"],...versions.revisions.map(x=>
      [x.revision,time(x.imported)+" · "+x.count+" 条 · "+x.revision.slice(0,12)])],"",{id:"macro-revision"});
    const vintage=input("",{type:"datetime-local",step:1,id:"macro-vintage"});
    const past=ctx.demo?null:details("回看历史批次",div("grid2",
      field("个人资料批次 · 北京时间",revision),field("本机入库截止 · 北京时间",vintage)),
      sub("选择已在入库截止时刻保存的批次。留空取范围内最新版本。"));
    const message=h("div",{role:"status",class:"note caution",hidden:true});
    const result=div("stack");
    let seq=0,manualTime=false;
    const calculate=btn("重算状态",run,"primary");
    const presets=[["顺风","09","23:00"],["分歧","10","23:00"],["承压","11","23:00"],
      ["时差","12","16:00"],["首发","12","21:00"],["采集滞后","12","22:15",true],["修订","12","23:00"]];
    const demos=ctx.demo?div("row mc-presets",...presets.map(([name,date,hour,collected])=>{
      const preset=btn(name,()=>{
        q.value="GLOBAL";
        day.value="2026-06-"+date;
        at.value=day.value+"T"+hour;
        manualTime=false;
        strict.checked=!!collected;
        return run();
      },"small");
      preset.title="6 月 "+date+" 日 "+hour+" 北京时间"+(collected?" · 严格模式":"");
      return preset;
    })):null;
    const toolbar=panel("按当时可见的资料判断市场环境",[
      div("mc-query",field("面板编号",q),field("观测日截止",day),
        field("可用截止 · 北京时间",at),calculate),
      div("row between",h("label",{class:"row muted"},strict,"仅用当时已采集的资料"),demos),
      past,verifier,message
    ],ctx.demo?[tag("模拟数据","info"),template]:sources);

    function dirty(text) {
      seq++;
      demos?.querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed","false"));
      message.hidden=false;
      message.textContent=text;
      result.replaceChildren();
    }
    toolbar.addEventListener("input",event=>{
      if(!verifier.contains(event.target)) dirty("条件已变更，请重算状态。");
    });
    at.oninput=()=>{manualTime=true};
    day.onchange=()=>{
      if(day.value&&!manualTime) at.value=day.value+"T23:00";
    };
    q.onkeydown=ev=>{if(ev.key==="Enter"&&!ev.isComposing) calculate.click()};
    async function run() {
      if(past&&!vintage.validity.valid) past.open=true;
      for(const c of [q,day,at,vintage]) if(!c.reportValidity()) return;
      if(!q.value.trim()) {q.focus();return}
      const params={q:q.value.trim(),day:day.value,at:local(at.value),strict:strict.checked};
      if(revision.value) params.revision=revision.value;
      if(vintage.value) params.vintage=local(vintage.value);
      dirty("正在核对五项指标与历史修订…");
      const token=seq;
      try {
        const r=await api("macro.run",params);
        if(token!==seq) return;
        result.replaceChildren(report(r,verifier));
        message.hidden=true;
        demos?.querySelectorAll("button").forEach((b,i)=>{
          const [,date,hour,collected]=presets[i];
          b.setAttribute("aria-pressed",String(r.panel==="GLOBAL"&&r.day==="2026-06-"+date&&
            time(r.at)===r.day+" "+hour+":00"&&r.strict===!!collected));
        });
      } catch(e) {
        if(token!==seq) return;
        message.textContent=e.message+" 请核对面板编号、资料批次与截止时间。";
        if(!e.shown) throw e;
      }
    }
    root.append(toolbar,result);
    if(ctx.demo) await run();
    else result.append(div("note","输入资料中的面板编号后重算状态。可以先在数据质量页核对各项资料的披露时间。"));
    return root;
  });
})();
