(() => {
  "use strict";
  const {h,div,btn,register,row,stack,plain,table,field,select,panel,api,signed,tag,go,fmt,empty,quote,spark,icon}=Desk;
  const market={CN:"沪深",HK:"香港",US:"美国",KR:"韩国"};
  const sub=(...v)=>div("sub",...v);
  const explain=x=>String(x??"").replaceAll("False","未通过").replaceAll("True","通过");
  const stockLink=r=>btn(r.symbol,()=>go("stock",{id:r.id}),"text");
  const signal=r=>r.signal?tag(r.signal.type.split(" ")[0],r.is_new?"good":"info"):r.invalidated?tag("失效","bad"):r.expired?tag("到期","warn"):plain("—","muted");
  const missing=ctx=>empty(ctx.day?"该日暂无可用标的":"还没有个人日报",
    ctx.day?"请在报告中心检查归档和失败项，或在顶部切换日期。":"在股票池导入证券和行情，再到报告中心生成第一份日报。",
    row(btn("管理股票池",()=>go("pools"),"primary"),btn("报告中心",()=>go("reports"))));
  function failures(report){
    if(!report?.failures?.length)return null;
    return panel("未完成的项目",report.failures.map(v=>div("note caution",h("b",null,v.id+"　"),v.reason)),btn("补充行情",()=>go("pools"),"quiet"));
  }
  function stockTable(rows){
    return table(["证券","市场","收盘","涨跌幅","阶段假设","信号","参考防线","研究分 / 覆盖","反证"],rows.map(r=>[
      stockLink(r),market[r.region],plain(fmt(r.close),"num"),signed(r.change_pct),r.stage,signal(r),
      plain(fmt(r.signal?.line,3),"num"),plain(fmt(r.score?.value,0)+" / "+fmt(r.score?.coverage,0),"num"),
      btn("查反证",()=>go("stock",{id:r.id,focus:"counter"}),"quiet")
    ]));
  }
  register("home",async ctx=>{
    const r=ctx.report,list=r?.rows||[],series=ctx.history.slice().reverse();
    const guide=div("welcome216",div("",h("strong",null,ctx.demo?"从一份研究报告开始":"继续上次的研究"),
      sub(ctx.demo?"先看关注理由、反证和执行条件。演练不联网，不会写入个人持仓。":"重开快照保留原判断。新研究可从已存批次或本地日线开始。")),
      row(btn(ctx.demo?"试读研究报告":"打开研究快照",()=>go(ctx.demo?"lab":"records216"),"primary"),
        btn(ctx.demo?"看历史对照":"连续前瞻观察",()=>go(ctx.demo?"factor216":"prospect216"))));
    const intro=div("row between",row(tag(ctx.demo?"模拟数据":"本地归档",ctx.demo?"warn":"good"),
      plain(ctx.demo?"五日模拟复盘 · 非真实行情":ctx.day?"复盘日 "+ctx.day:"尚未生成报告","muted")),
      row(btn([icon("global215",16),"全球数据与公司研究"],()=>go("global215")),btn([icon("plus",16),"管理股票池"],()=>go("pools")),btn([icon("reports",16),ctx.demo?"查看日报":"生成日报"],()=>go("reports",ctx.demo?{open:ctx.day}:{}),"primary")));
    if(!list.length)return stack(guide,intro,failures(r),missing(ctx));
    const last=series.at(-1),previous=series.at(-2);
    function card(title,key,glyph,number,hint,ink){
      return div("stat",div("stat-label",icon(glyph,16),title),div("metric",number),sub(hint),
        key?spark(series.map(i=>i[key]),ink):null);
    }
    const overview=div("stats",
      card("有效标的","symbols","bars",[list.length,h("small",null,"/ "+r.requested)],"失败项 "+r.failures.length),
      card("在途信号","active","stock",last.active,"当日新增 "+last.new,"#4773b7"),
      card("当日失效","invalid","alert",last.invalid,previous?"上期 "+previous.invalid+" 项":"首期观察","#c2703b"),
      div("stat",div("stat-label",icon("knowledge",16),"待核资料"),div("metric",ctx.queue??"—"),sub("当前知识队列"),
        div("stat-jump",btn(["去核对",icon("right",14)],()=>go("knowledge",{tab:"queue"}),"quiet"))));
    const chart=div("compact"),watch=div("watch");
    let seq=0;
    async function pick(s){
      const n=++seq;
      for(const node of watch.children)node.classList.toggle("active",node.dataset.id===s.id);
      try{
        const {body}=await quote(ctx,s,true);
        if(n===seq)chart.replaceChildren(body);
      }catch(e){if(n===seq)chart.replaceChildren(empty("图形暂不可用",e.message))}
    }
    for(const s of list.slice(0,10)){
      const b=btn([div("quote-id",h("b",null,s.symbol),sub(s.stage+" · "+(s.sector_symbol?s.sector_label:market[s.region]))),
        signal(s),signed(s.change_pct)],()=>pick(s));
      b.dataset.id=s.id;watch.append(b);
    }
    await pick(list[0]);
    const movements=(r.tracking?.changes||[]).filter(x=>x.terminal||x.current?.signal||x.observations?.length);
    return stack(guide,intro,overview,
      div("split",panel("行情复盘",chart),panel("自选动态",watch,btn(["查看市场",icon("right",14)],()=>go("markets"),"quiet"))),
      failures(r),panel("信号与风险",stockTable(list),sub("研究分仅用于排序")),
      movements.length?panel("与上期比较",movements.slice(0,8).map(x=>div("row",plain(x.symbol,"strong"),tag(x.status),plain(x.summary,"muted")))):null);
  });

  register("markets",async ctx=>{
    const r=ctx.report;
    if(!r?.rows?.length)return stack(failures(r),missing(ctx));
    const body=stack(),tabs=div("tabs"),regions=[...new Set(r.rows.map(s=>s.region))];
    function filter(region){
      for(const b of tabs.children)b.classList.toggle("active",b.value===region);
      const matches=x=>region==="all"||region===x.region,rows=r.rows.filter(matches),sectors=r.sectors.filter(matches);
      const benchmarks=r.markets.filter(matches).map(item=>panel(item.benchmark,
        [div("quote",plain(fmt(item.close),"price"),signed(item.change_pct),tag(item.environments.join(" / "),"info")),
         row(plain("5 日","sub"),signed(item.r5),plain("20 日","sub"),signed(item.r20),plain("量比 "+fmt(item.ratio),"muted")),
         div("muted",explain(item.evidence)),div("note",item.review),
         sub("池内上涨 "+item.advancing+" / "+item.members+"　市场宽度 "+(item.breadth==null?"未提供":fmt(item.breadth)+"%"))],
        tag(market[item.region])));
      const histories=ctx.history.flatMap(d=>d.markets.filter(matches).map(m=>[d.day,market[m.region],m.benchmark,
        signed(m.change_pct),m.environments.join(" / "),m.breadth==null?"缺数据":fmt(m.breadth)+"%"]));
      body.replaceChildren(div("grid3",benchmarks),panel("板块相对强弱",sectors.length?table(
        ["板块","市场","行业基准","5 日","20 日","较宽基超额","较上期变化"],sectors.map(x=>[
          x.label,market[x.region],x.symbol,signed(x.r5),signed(x.r20),signed(x.excess),x.rotation==null?"首期":signed(x.rotation)])):
        div("note","没有行业序列，请在股票池补充行业基准。")),
        panel("市场内标的",stockTable(rows)),panel("交易日对照",table(["日期","市场","基准","当日","环境","宽度"],histories)));
    }
    for(const key of ["all",...regions]){const b=btn(market[key]||"全部市场",()=>filter(key));b.value=key;tabs.append(b)}
    filter("all");
    return stack(tabs,sub("按交易所当地日期查看当前归档。各市场可能休市或缺行，池内上涨占比只描述所选标的。"),failures(r),body);
  });

  function cases(item){
    const rows=[];
    function append(label,c){
      if(!c)return;
      const out=c.outcome||c;
      rows.push([label,c.symbol||item.symbol,c.date||c.state?.date,c.state?.stage||c.stage||"—",out.status||c.signal||"—",signed(out.returns?.["5"]),signed(out.returns?.["20"]),out.through||"—"]);
    }
    for(const c of item.cases?.nearest||[])append("跨证券",c);
    for(const [k,c] of Object.entries(item.cases?.controls||{}))append(k,c);
    for(const c of item.own?.nearest||[])append("同证券",c);
    append("同证券反例",item.own?.adverse);
    return panel("相似案例与后续演变",rows.length?[table(["对照类型","证券","截点","阶段","结果 / 信号","5 日","20 日","观察至"],rows),
      sub("未触发、退市与观察期不足时保留缺项。精选近邻和反例不能用于推算胜率。")]:div("note","没有满足条件的历史样本。"),
      btn("历史验证",()=>go("study"),"quiet"));
  }
  register("stock",async ctx=>{
    const rows=ctx.report?.rows||[];
    if(!rows.length)return stack(failures(ctx.report),missing(ctx));
    const s=rows.find(x=>x.id===ctx.params.id)||rows[0];
    const selector=select(rows.map(x=>[x.id,x.symbol+"  ·  "+market[x.region]]),s.id,{"aria-label":"研究标的",onchange:e=>go("stock",{id:e.target.value})});
    const top=div("row between",row(selector,tag(s.kind==="ETF"?"ETF":"个股"),plain(s.currency+" · "+s.environment,"muted")),
      btn("打开原报告",()=>go("reports",{open:ctx.day})));
    let body,info;
    try{({body,info}=await quote(ctx,s))}catch(e){body=div("note caution",e.message)}
    const detail=info?.detail,key=detail?.key||detail?.retired;
    const marks=(info?.points||[]).filter(p=>p.events?.length||p.key).reverse().map(p=>[
      p.date,p.stage,p.key?.kind||"—",p.events.map(e=>e.event).join("、")||"—",fmt(p.signal?.line??p.events[0]?.line,3),
      btn("查依据",()=>go("knowledge",{q:p.events[0]?.event.split(" ")[0]||"关键K"}),"quiet")]);
    const proof=panel("证据与反证",[
      h("h3",null,"支持依据"),...s.evidence.map(x=>div("muted",explain(x))),
      h("h3",null,"反面证据"),...s.counter.map(x=>div("note caution",explain(x))),
      h("h3",null,"下次观察"),div("note",s.plan)]);
    const conditions=Object.entries(s.checks||{}).map(([term,checks])=>div("detail-row",
      div("row between",h("b",null,term),btn("查看规则",()=>go("knowledge",{q:term}),"quiet")),
      row(Object.entries(checks).map(([name,test])=>tag((test?"✓ ":"× ")+name,test?"good":"warn")))));
    if(ctx.params.focus==="counter")requestAnimationFrame(()=>{proof.tabIndex=-1;proof.focus();proof.scrollIntoView({block:"center"})});
    const hypotheses=Object.entries(detail?.hypotheses||{}).map(([label,test])=>
      div("detail-row",row(h("strong",null,label),tag(test.match?"条件匹配":"未确认",test.match?"good":"")),
        div("muted",explain(test.evidence)),sub("反证　"+explain(test.counter))));
    const score=s.score||{};
    return stack(top,panel("日 K 与成交量",body),div("grid2",proof,panel("阶段假设",hypotheses.length?div("",hypotheses):s.stage)),
      panel("关键 K 与信号记录",[
        key?div("note",key.date+"　"+key.kind+" · "+key.status+"　参考区间 "+fmt(key.low,3)+" – "+fmt(key.high,3)):
          sub("当前没有跟踪中的关键 K。下表列示可复核的历史标记。"),
        marks.length?table(["日期","阶段","关键 K","当日事件","参考位","依据"],marks):sub("该窗口未出现结构标记。")]),
      div("grid2",panel("触发条件",div("",conditions)),panel("研究评分",[
        div("quote",plain(fmt(score.value,0),"price"),plain("覆盖权重 "+fmt(score.coverage,0)+" / 100","muted")),
        ...Object.values(score.parts||{}).map(p=>h("details",null,h("summary",null,p.label+"　"+fmt(p.points,0)+" / "+p.weight),sub(explain(p.evidence)))),
        sub("缺失项不补分，评分不代表上涨概率。")])),cases(s));
  });
})();
