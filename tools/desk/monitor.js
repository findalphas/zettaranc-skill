(() => {
  "use strict";
  const {register,h,btn,select,field,panel,tag,row,div,stack,plain,fmt}=window.Desk;
  const {sub,bold,details,short,time,listing,downloads,queryPage}=window.Desk.reportTools;
  const phases={reference:"前段",recent:"近期"};
  const states={alert:"衰减预警",watch:"继续观察",stable:"未越线",insufficient:"证据不足"};
  const tones={alert:"bad",watch:"warn",stable:"good",insufficient:""};
  const status={ok:"已计入",pending:"未到期",overlap:"重叠",purged:"跨段隔离",
    absent:"缺信号",missing:"缺行情",calendar:"缺日历"};
  const kinds={monitor:"监测计划",observation:"信号登记",trackbar:"监测行情"};
  const badge=g=>tag(states[g.state],tones[g.state]);
  const percent=x=>x==null?"—":fmt(x*100)+"%";
  const pp=x=>x==null?"—":(x>0?"+":"")+fmt(x*100);
  const delta=x=>plain(pp(x),"num "+(x>0?"positive":x<0?"negative":""));
  const interval=g=>g.low==null?"暂不可估":pp(g.low)+" 至 "+pp(g.high);
  const list=items=>h("ul",null,items.map(x=>h("li",null,x)));
  const rule=(p,id)=>[id,p.rules[id].signal,p.rules[id].version].join(" · ");
  const groupName=(p,g)=>[rule(p,g.rule),g.market,g.environment,g.horizon+" 日"].join(" / ");
  const metric=(label,value,hint)=>div("mn-fact",sub(label),bold(value),sub(hint));
  const values=(items,key)=>[...new Set(items.map(x=>x[key]))];
  const filter=(choices,label,value="")=>select([["",label],...Object.entries(choices)],value,{"aria-label":label});
  const groupFilters=(plan,items,onchange,active={})=>{
    const controls={},fields=[];
    for(const [key,label] of Object.entries({rule:"规则版本",market:"市场",environment:"环境",horizon:"期限"})) {
      const choices=values(items,key).sort((a,b)=>typeof a==="number"?a-b:a.localeCompare(b,"zh-CN"));
      controls[key]=select([["","全部"],...choices.map(x=>[x,
        key==="rule"?rule(plan,x):key==="horizon"?x+" 日":x])],active[key],{"aria-label":label});
      controls[key].onchange=onchange;
      fields.push(field(label,controls[key]));
    }
    return {
      view:div("mn-select",fields),
      match:x=>Object.entries(controls).every(([k,c])=>!c.value||String(x[k])===c.value),
      clear:()=>Object.values(controls).forEach(c=>{c.value=""})
    };
  };

  // 四个交易期限共用横轴。点与区间只取后端结果，缺失时保留空位。
  function chart(groups,active,threshold,choose) {
    const range=Math.max(threshold,...groups.flatMap(g=>[g.change,g.low,g.high].map(x=>Math.abs(x||0))))||.01;
    const x=value=>150+135*value/range;
    function trace(g) {
      const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
      svg.setAttribute("viewBox","0 0 300 38");
      svg.setAttribute("aria-hidden","true");
      function shape(name,attrs) {
        const node=document.createElementNS(svg.namespaceURI,name);
        Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,v));
        svg.append(node);
      }
      shape("line",{x1:15,x2:285,y1:19,y2:19,class:"mn-axis"});
      shape("line",{x1:150,x2:150,y1:0,y2:38,class:"mn-zero"});
      shape("line",{x1:x(-threshold),x2:x(-threshold),y1:0,y2:38,class:"mn-limit"});
      if(g.low!=null&&g.high!=null) {
        shape("line",{x1:x(g.low),x2:x(g.high),y1:19,y2:19,class:"mn-ci"});
        for(const end of [g.low,g.high]) shape("line",{x1:x(end),x2:x(end),y1:13,y2:25,class:"mn-ci"});
      }
      if(g.change!=null) shape("circle",{cx:x(g.change),cy:19,r:5});
      return svg;
    }
    const rows=groups.map(g=>{
      const b=btn([bold(g.horizon+" 日"),trace(g),delta(g.change),badge(g)],()=>choose(g),"mn-plot mn-"+g.state);
      b.setAttribute("aria-pressed",String(g===active));
      b.setAttribute("aria-label",g.horizon+" 日，"+states[g.state]+"，净超额变化 "+
        (g.change==null?"暂无数据":pp(g.change)+" 个百分点")+"，近似 95% 区间 "+interval(g));
      return b;
    });
    return div("mn-chart",div("mn-plot mn-head","期限",div("row between",
      plain(pp(-range)),plain("0"),plain(pp(range))),"变化","状态"),rows,
      sub("点为近期减前段的平均净超额变化，横线为近似 95% 区间，单位为百分点。橙色虚线为预警线 ",pp(-threshold),"。"));
  }

  function overview(r,active,open) {
    const p=r.plan,s=r.summary;
    const facts=div("mn-facts",
      metric("登记覆盖率",percent(s.coverage),"应登记 "+s.expected+" 点，已见 "+s.observed+" 点"),
      metric("已计入窗口",s.counts.ok||0,"含未触发对照"),
      metric("触发后失败",s.failures,"有效窗口净超额 ≤ 0"),
      metric("衰减预警",s.alerts,"共 "+r.groups.length+" 组，分期限统计"));
    const snapshot=panel("样本外跟踪",facts,sub("计划 ",p.start," 至 ",p.end,"　近期始于 ",p.split,"　往返 ",p.cost_bps," 基点"));
    if(!active) return stack(snapshot,div("note","当前截点尚无可分组的信号登记。请核对计划日期、信号与采集时刻。"),
      btn("核对观察窗口",()=>open(2)));
    const dims=div("mn-select mn-keys"),plot=div("stack"),info=div("stack");
    const plan=panel("净超额变化",[dims,plot],sub("信号后次开至期末收盘 · 标的扣费，基准毛收益"));
    const controls={};
    function draw(key) {
      let rows=r.groups,reset=false;
      for(const k of ["rule","market","environment"]) {
        const c=controls[k],choices=values(rows,k);
        if(reset||!c.options.length) {
          c.replaceChildren(...choices.map(v=>h("option",{value:v},k==="rule"?rule(p,v):v)));
          if(choices.includes(active[k])) c.value=active[k];
        }
        if(k===key) reset=true;
        rows=rows.filter(g=>g[k]===c.value);
      }
      active=rows.find(g=>g.horizon===active.horizon)||rows[0];
      const g=active,a=g.reference,b=g.recent;
      plot.replaceChildren(chart(rows.slice().sort((x,y)=>x.horizon-y.horizon),g,p.decay,next=>{
        active=next;
        draw();
        plot.querySelector("button[aria-pressed=true]").focus({preventScroll:true});
      }));
      const score=(label,v)=>div("mn-score",sub(label),bold(percent(v.excess)),
        sub("有效 "+v.n+" 窗 · "+v.clusters+" 个时间块"),
        sub("窗口覆盖 ",percent(v.coverage)));
      info.replaceChildren(panel(g.horizon+" 日 · 触发组",[
        div("mn-scores",score("前段净超额",a),score("近期净超额",b)),
        div("mn-band",sub("变化的近似 95% 区间 · 百分点"),bold(interval(g))),
        div("note"+(g.state==="alert"||g.state==="watch"?" caution":""),g.reason),
        sub("基准 ",p.benchmarks[g.market]," · 仅用于复查，不自动调参。"),
        row(btn("比较未触发组",()=>open(1,g),"small"),btn("查看本组窗口",()=>open(2,g),"small"))
      ],badge(g)));
    }
    for(const [key,label] of Object.entries({rule:"规则版本",market:"市场",environment:"环境"})) {
      controls[key]=select([],null,{"aria-label":label,onchange:()=>draw(key)});
      dims.append(field(label,controls[key]));
    }
    draw();
    return stack(snapshot,div("mn-split",plan,info),
      panel("窗口去向",[
        div("mn-counts",Object.entries(status).map(([k,v])=>
          btn([plain(v),bold(s.counts[k]||0)],()=>open(2,null,k),"small"))),
        sub("每个观察点按四个期限分别跟踪。选择状态可核对全计划窗口。各期限可能来自同一观察点，不可合计为独立样本。")
      ]));
  }

  function compare(r,initial,open) {
    const p=r.plan;
    const result=div("stack"),detail=div("stack");
    const f=groupFilters(p,r.groups,update,initial||{});
    const state=filter(states,"全部预警状态");
    state.onchange=()=>update();
    const reset=btn("清除筛选",()=>{f.clear();state.value="";update()},"small");
    function show(g,focus=false) {
      const parts=[[g.reference,"前段 · 触发"],[g.recent,"近期 · 触发"],
        [g.control_reference,"前段 · 未触发"],[g.control_recent,"近期 · 未触发"]];
      const paired=key=>div("",bold(phases[key]+"　"),"同日可比 ",g[key].paired_days," 日，平均差 ",percent(g[key].paired_gap));
      detail.replaceChildren(panel(groupName(p,g),[
        row(badge(g),bold("变化 "+pp(g.change)+"　近似 95% 区间 "+interval(g)),sub("单位为百分点")),
        div("note"+(g.state==="alert"?" caution":""),g.reason),
        listing(["分段","有效 / 总窗","时间块","信号覆盖","窗口覆盖","胜 / 负","毛收益","往返成本","净收益","基准","净超额","MFE","MAE"],
          parts,([x,label])=>[plain(label,"nowrap"),x.n+" / "+x.total,x.clusters,percent(x.signal_coverage),
            percent(x.coverage),x.wins+" / "+x.losses,...["gross","cost","net","benchmark","excess","mfe","mae"].map(k=>percent(x[k]))]),
        sub("以净超额大于零计胜，持有期相交的窗口合成时间块。各项按有效窗口等权平均。MFE、MAE 分别为标的最大有利与不利毛波动。"),
        div("mn-pairs",paired("reference"),paired("recent")),
        sub("同日比较先取当天触发组与未触发组各自平均净超额，再将两组之差按日等权。未触发对照仅供反证。"),
        details("覆盖与预警条件",sub("信号覆盖按同一规则和市场统计，包含缺信号的观察点。窗口覆盖为有效窗数除以有效、缺行情与缺日历窗的合计。"),
          sub("两段各至少 ",p.min_count," 个有效触发样本、3 个持有期时间块，信号和窗口覆盖均至少 ",percent(p.min_coverage),
            "。近似区间须可估，上界不高于 ",pp(-p.decay)," 个百分点才预警。多组并看可能偶然越线。"))
      ],btn("查看本组窗口",()=>open(2,g),"small")));
      if(focus) {
        detail.tabIndex=-1;
        detail.focus();
      }
    }
    function update() {
      const groups=r.groups.filter(x=>f.match(x)&&(!state.value||x.state===state.value));
      const prior=Object.keys(states);
      groups.sort((a,b)=>prior.indexOf(a.state)-prior.indexOf(b.state));
      detail.replaceChildren();
      if(groups.length) show(groups[0]);
      result.replaceChildren(listing(["规则版本","市场 / 环境","期限","有效窗 · 前 / 近","前段净超额","近期净超额",
        "变化 · 百分点","近似 95% 区间","预警状态","对照"],
        groups,g=>[rule(p,g.rule),[g.market,sub(g.environment)],g.horizon+" 日",g.reference.n+" / "+g.recent.n,
          percent(g.reference.excess),percent(g.recent.excess),delta(g.change),interval(g),badge(g),
          btn("选看",()=>show(g,true),"small")],"当前条件下没有分组，可清除筛选后重新选择。"));
    }
    update();
    return stack(panel("分组筛选",[f.view,sub("按当前筛选先展示首组。可在下方分组表中选看其他组合。")],[state,reset]),
      detail,panel("全部匹配组",result,sub("净超额变化与区间以百分点表示")));
  }

  function inspect(r,active,category,open) {
    const output=div("stack"),p=r.plan;
    const f=groupFilters(p,r.windows,update,active||{});
    const phase=filter(phases,"全部时段");
    const condition=filter(status,"全部窗口状态",category);
    const group=filter({yes:"触发",no:"未触发",failed:"触发后失败",unknown:"未登记"},"全部判断");
    const symbol=filter(Object.fromEntries(p.universe.map(x=>[x,x])),"全部标的");
    const more=[symbol,phase,group,condition];
    more.forEach(c=>c.onchange=update);
    const clear=btn("清除筛选",()=>{more.forEach(c=>{c.value=""});f.clear();update()},"small");
    function update() {
      const rows=r.windows.filter(x=>f.match(x)&&(!phase.value||x.period===phase.value)&&
        (!symbol.value||x.symbol===symbol.value)&&(!condition.value||x.status===condition.value)&&
        (!group.value||(group.value==="failed"?x.triggered&&x.status==="ok"&&x.excess<=0:
          x.triggered===({yes:true,no:false,unknown:null})[group.value]))).sort((a,b)=>b.date.localeCompare(a.date));
      output.replaceChildren(row(bold(rows.length+" 窗"),sub("按信号日从近到远。展开窗口状态查看原因、基准和收益。")),
        listing(["信号日 / 时段","标的 / 市场","规则 / 环境","期限","判断","窗口状态 / 详情","净超额","MFE / MAE","证据"],
          rows,x=>[ [x.date,sub(phases[x.period])],[bold(x.symbol),sub(x.market)],
            [rule(p,x.rule),sub(x.environment)],x.horizon+" 日",
            [x.triggered==null?tag("未登记","warn"):x.triggered?tag("触发","info"):tag("未触发"),
              x.triggered&&x.status==="ok"&&x.excess<=0?sub("触发后失败"):null],
            details(status[x.status],bold(x.reason),sub("登记说明　",x.observation_reason||"—"),
              sub("观察窗口　",x.entry_day||"—"," 至 ",x.exit_day||"—"),
              sub("开盘 / 到期收盘　",x.entry_price??"—"," / ",x.exit_price??"—"),
              sub("毛收益 ",percent(x.gross),"　成本 ",percent(x.cost),"　净收益 ",percent(x.net)),
              sub("同期基准 ",x.benchmark_symbol,"　",percent(x.benchmark))),
            percent(x.excess),[percent(x.mfe),sub(percent(x.mae))],
            btn("追溯",()=>open(4,x),"small")],"没有符合条件的窗口，可清除筛选后重试。"));
    }
    update();
    return panel("逐窗复查",[f.view,row(more),output],clear);
  }

  function frozen(r) {
    const p=r.plan;
    return stack(panel("冻结方案",[
      div("mn-facts",metric("冻结日",p.date,"可用 · 北京 "+time(p.known)),
        metric("前段起点",p.start,"按交易所当地日历"),
        metric("近期起点",p.split,"跨段的前期窗口单列"),
        metric("最后观察日",p.end,"之后仍跟踪到期结果")),
      row(tag("观察池 "+p.universe.length+" 只"),p.universe.join("、")),
      row(tag("环境"),p.environments.join("、")),
      div("note",p.basis),
      listing(["市场","固定基准","抽样日历"],Object.keys(p.schedule),m=>[m,p.benchmarks[m],
        details(p.schedule[m].length+" 个观察日",p.schedule[m].join("、"))]),
      sub("计划指纹　",h("code",null,r.plan_hash)),
      sub("交易日历 ",r.calendar.version,"　",short(r.calendar.sha256)),
      r.demo?null:sub("首次保存计划 · 北京 ",time(r.registration.registered)),
      r.registration.late.length?details("核对补录或提前登记 · "+r.registration.late.length+" 条",
        listing(["规则","市场","首次入库 · 北京","观察指纹"],r.registration.late,
          x=>[x.rule,x.market,time(x.imported),short(x.sha256)])):null
    ],tag(p.id,"info")),
    panel("登记规则与阈值",[
      listing(["编号","买点","版本","定义"],Object.entries(p.rules),([id,v])=>[id,v.signal,v.version,v.definition]),
      div("mn-facts",metric("往返成本",p.cost_bps+" 基点","从标的毛收益扣除一次"),
        metric("每段最低样本",p.min_count+" 窗","且至少 3 个时间块"),
        metric("最低覆盖",percent(p.min_coverage),"信号与窗口分别核对"),
        metric("衰减预警线",pp(-p.decay),"单位为百分点")),
      sub("按登记后的下一个交易日开盘至第 5、10、20、60 个交易日收盘计算。各期限对触发和未触发分别隔离重叠。"),
      sub("预警依据触发组近期与前段的净超额变化。核查失败、未触发和缺失样本后再决定是否另立试验。")
    ]));
  }

  function evidence(r,verifier,target,open) {
    const type=filter(kinds,"全部证据类别");
    const raw=div("stack");
    const scope=target?row(bold([target.symbol,target.date,target.rule,target.horizon+" 日"].join(" · ")),
      sub("仅列计划、该次登记及窗口内标的和基准的可见版本。"),btn("查看全部证据",()=>open(4),"small")):null;
    function related(x) {
      if(!target||x.kind==="monitor") return true;
      if(x.kind==="observation") return x.symbol===target.symbol&&x.date===target.date&&x.rule===target.rule;
      return x.kind==="trackbar"&&[target.symbol,target.benchmark_symbol].includes(x.symbol)&&
        target.entry_day&&x.date>=target.entry_day&&x.date<=(target.exit_day||r.day);
    }
    function draw() {
      const rows=r.evidence.filter(x=>related(x)&&(!type.value||x.kind===type.value)).reverse();
      raw.replaceChildren(listing(["日期","类别 / 标的","可用 · 北京","采集 · 北京","来源与授权","原始记录"],rows,
        x=>[x.date,[kinds[x.kind],sub(x.symbol||x.id)],time(x.known),time(x.collected),
          [x.source,sub(x.license||"未注明"),sub(x.reason)],
          details("第 "+x.version+" 版",short(x.sha256),h("pre",null,JSON.stringify(x,null,2)))]));
    }
    type.onchange=draw;
    draw();
    const source=panel("可见原始证据",[scope,raw],type);
    const report=panel("完整报告与复核",[
      row(tag("V"+r.version),bold(r.monitor),"资料日 "+r.day,"可用截止 · 北京 "+time(r.at)),
      sub("批次入库 ",time(r.imported)," · 入库截止 ",r.vintage?time(r.vintage):"未限定"),
      div("grid3",[["数据批次",r.revision],["证据指纹",r.evidence_hash],["计算指纹",r.fingerprint]]
        .map(([k,v])=>div("",sub(k),h("code",null,v)))),
      downloads("monitor",r.monitor,r,verifier),
      sub("导出当前完整报告，包含登记和行情明细，不受页面筛选影响。请在本机保管，用原程序和相同批次复核。"),
      details("阅读中文报告",h("pre",null,r.markdown))
    ]);
    return stack(target?source:report,panel("方法与反证",r.reading.length?[
      sub("纪要用于回查判断依据和反例。统计只采用计划中登记的样本。"),
      div("grid2",r.reading.map(n=>h("a",{href:"/reader/pages/"+n.note+".html#"+n.anchor,
        target:"_blank",rel:"noopener"},n.note+" · "+n.anchor+"　"+n.topic+" ↗")))
    ]:sub("当前截点或严格模式下未列出可回查的纪要。")),target?report:source);
  }

  function report(r,verifier) {
    const tabs=div("tabs"),body=div("stack");
    const order=Object.keys(states);
    const priority=r.groups.slice().sort((a,b)=>order.indexOf(a.state)-order.indexOf(b.state))[0];
    const entries=[
      ["监测总览",()=>overview(r,priority,open)],
      ["分组对照",group=>compare(r,group,open)],
      ["逐窗复查",(g,status)=>inspect(r,g,status,open)],
      ["冻结方案",()=>frozen(r)],
      ["证据与导出",x=>evidence(r,verifier,x,open)]
    ];
    const buttons=entries.map(([label],i)=>btn(label,()=>open(i)));
    tabs.append(...buttons);
    function open(i,...params) {
      buttons.forEach((b,j)=>{
        b.classList.toggle("active",j===i);
        b.setAttribute("aria-pressed",String(i===j));
      });
      body.replaceChildren(entries[i][1](...params));
      if(tabs.isConnected&&!tabs.contains(document.activeElement)) buttons[i].focus();
    }
    open(0);
    const replay=r.registration.mode==="replay";
    return stack(!r.demo&&r.evidence.some(d=>/模拟|虚构/.test(d.source))?
      div("note caution","本批资料含模拟来源，仅供练习。"):null,
      replay?div("note caution","仅供回放。计划未在可用时刻至观察期开始前完成首次入库，所有组暂停预警。"):
        r.registration.late.length?div("note caution","发现补录或提前登记，相关规则和市场暂停预警。请打开冻结方案核对。"):null,
      div("row between",tabs,row(bold(r.monitor),sub(r.strict?"按实际采集":"按可用时刻"," · 北京 ",time(r.at)))),
      body,r.warnings.length?div("note caution",details("研究限制与待核事项 · "+r.warnings.length,list(r.warnings))):null,
      sub("监测方案 ",short(r.plan_hash),"　数据批次 ",short(r.revision),"　结果仅供复查，不自动调整规则。"));
  }

  register("monitor",ctx=>queryPage(ctx,{
    kind:"monitor",label:"策略持续监测",example:"WATCH",queryLabel:"计划编号",dayLabel:"资料日截止",action:"重算监测",
    title:"按冻结计划跟踪样本外表现",
    guide:"下载模板，先固定观察池、抽样日、基准、规则和阈值，再逐批补充信号登记以及标的和基准行情。保留未触发记录。",
    presets:[["分段之前","2026-01-30","23:00"],["近期跟踪","2026-05-29","23:00"],
      ["严格采集","2026-05-29","23:00",true],["计划末日","2026-06-12","23:00"]]
  },report));
})();
