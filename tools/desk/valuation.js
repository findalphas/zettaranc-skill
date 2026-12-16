(() => {
  "use strict";
  const {register,api,h,btn,field,select,input,table,panel,tag,toast,icon,go,
         row,div,stack,plain,fmt} = window.Desk;

  const sub = (...parts) => div("sub",...parts);
  const bold = text => h("strong",null,text);
  const details = (label,...parts) => h("details",null,h("summary",null,label),stack(parts));
  const missing = label => div("val-missing",label);
  const short = hash => hash ? h("code",{title:hash},hash.slice(0,12)) : "—";
  const number = x => {
    if(!Number.isFinite(x)) return "—";
    if(x && (Math.abs(x)<.005 || Math.abs(x)>=1e12)) return x.toExponential(2);
    return fmt(x);
  };
  const percent = x => Number.isFinite(x) ? number(x*100)+"%" : "—";
  const multiple = x => Number.isFinite(x) ? number(x)+"×" : "—";
  const bj = new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",
    day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
  const time = iso => iso ? bj.format(new Date(iso)) : "未记录";
  const dayEnd = day => day+"T23:59:59";
  const local = value => (value.length===16 ? value+":00" : value)+"+08:00";
  const template = () => h("a",{href:"/zettaranc-research/data/valuation-demo.json",download:"valuation-demo.json"},
    icon("down",15)," 下载估值模板");
  function list(labels,rows,label) {
    if(!rows.length) return missing("该截点没有可见资料。");
    const box=table(labels,rows);
    box.tabIndex=0;
    box.setAttribute("aria-label",label||labels.join("、"));
    return box;
  }
  function download(name,value) {
    const url=URL.createObjectURL(new Blob([value],{type:"text/plain;charset=utf-8"}));
    h("a",{href:url,download:name}).click();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
  }

  const styleName = {growth:"成长 · 预测利润",cycle:"周期 · 正常化利润"};
  const labels = {statement:"财报",estimate:"盈利预测",action:"公司行动",bar:"行情",
    calendar:"日历",identity:"证券身份",financial:"财务指标"};
  const scope = x => ({consolidated:"合并",standalone:"单体"}[x]||x||"—");
  const stamp = r => [r.date,r.period,r.currency,r.standard,scope(r.scope)].filter(Boolean).join(" · ");
  const million = value => Number.isFinite(value) ? number(value/1e6) : "—";
  const unit = r => "百万 "+r.identity.currency;
  const warning = text => div("note caution",text);
  const method = (label,description) => div("val-item",sub(label),bold(description));

  function overview(r) {
    const {identity:id,metrics:m}=r;
    const item=(label,key,formula)=>{
      const x=m[key];
      return div("val-metric",sub(label),
        x?.value==null ? tag("停用","warn") : div("val-value",multiple(x.value)),
        sub(x?.reason||formula));
    };
    return div("val-summary",
      div("val-id",row(h("h2",null,id.symbol),tag(id.currency,"info")),bold(id.name),
        sub("当日原始收盘 ",bold(number(r.price))),sub("财报 ",r.statement?.date||"缺失"," ",r.statement?.period||"")),
      item("市盈率 PE","pe","市值 / 归母净利"),item("市净率 PB","pb","市值 / 归母权益"),
      item("市销率 PS","ps","市值 / 营收"),item("EV / EBITDA","ev_ebitda","企业价值 / EBITDA"));
  }

  function sensitivity(r) {
    const cells=r.sensitivity, a=r.assumptions.scenarios[1];
    if(!cells.length) return panel("DCF 敏感性",missing(r.scenarios[1]?.dcf_reason||"当前资料不足以计算敏感性。"));
    const ws=[...new Set(cells.map(x=>x.wacc))], gs=[...new Set(cells.map(x=>x.terminal))];
    const vals=cells.map(x=>x.value).filter(Number.isFinite);
    const lo=Math.min(...vals), hi=Math.max(...vals), reasons=new Set();
    const rows=ws.map(w=>h("tr",null,h("th",{scope:"row"},percent(w)),gs.map(g=>{
      const x=cells.find(c=>c.wacc===w&&c.terminal===g);
      const center=Math.abs(w-a.wacc)<1e-10 && Math.abs(g-a.terminal)<1e-10;
      const shade=x?.value==null ? "void" : (hi===lo ? 2 : Math.round((x.value-lo)/(hi-lo)*4));
      if(x?.reason) reasons.add(x.reason);
      return h("td",{class:"val-tone-"+shade+(center?" val-base":""),title:x?.reason||(center?"基准参数":"")},
        number(x?.value));
    })));
    return panel("DCF 敏感性",[
      sub("行是折现率 WACC，列是永续增长率 g。边框标出基准情景。"),
      div("val-matrix",h("table",{"aria-label":"折现率与永续增长率对每股估值的影响"},
        h("thead",null,h("tr",null,h("th",{scope:"col"},"WACC / g"),gs.map(g=>h("th",{scope:"col"},percent(g))))),
        h("tbody",null,rows))),
      ...[...reasons].map(s=>sub(s))
    ],sub(r.identity.currency+" / 股"));
  }

  function track(value,low,high,close) {
    // 共用包含零的横轴，价格只作为参考线。无有效值时不画柱体。
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 400 16");
    svg.setAttribute("preserveAspectRatio","none");
    svg.setAttribute("aria-hidden","true");
    const pos=x=>400*(x-low)/(high-low);
    function rect(x,width,cls) {
      const n=document.createElementNS(svg.namespaceURI,"rect");
      for(const [k,v] of Object.entries({x,y:0,width,height:16,rx:2,class:cls})) n.setAttribute(k,v);
      svg.append(n);
    }
    if(Number.isFinite(value)) rect(Math.min(pos(0),pos(value)),Math.abs(pos(value)-pos(0)),"val-fill");
    if(low<0) rect(pos(0)-1,2,"val-origin");
    if(Number.isFinite(close)) rect(pos(close)-1.5,3,"val-close");
    return svg;
  }
  function chart(r) {
    const prices=[r.price,...r.scenarios.flatMap(x=>[x.pe_value,x.dcf_value])].filter(Number.isFinite);
    const low=Math.min(0,...prices),high=Math.max(0,...prices)*1.04||1;
    const legend=(key,label)=>row(plain("","val-key "+key),sub(label));
    const line=(label,key,x)=>div("val-line "+key,plain(label,"sub"),track(x,low,high,r.price),bold(number(x)));
    return panel("每股估值",[
      row(legend("val-pe","市盈率法"),legend("val-dcf","现金流折现法"),
        r.price==null?tag("未取得当日收盘","warn"):legend("val-price","原始收盘 "+number(r.price))),
      div("val-chart",r.scenarios.map(s=>div("val-pair",bold(s.name),
        div("",line("PE","val-pe",s.pe_value),line("DCF","val-dcf",s.dcf_value))))),
      sub(r.basis)
    ],sub(r.identity.currency+" / 股"));
  }

  function bridge(r) {
    return panel("从企业价值到每股价值",[
      div("val-facts",method("市值",million(r.market_cap)),method("净负债",million(r.net_debt)),
        method("净负债与非普通股权益合计",million(r.bridge)),method("企业价值 EV",million(r.ev)),
        method("拆并调整倍数",multiple(r.split_factor)),method("调整后股数 · 百万股",million(r.shares))),
      sub("市值按未复权收盘与调整后股数计算。DCF 企业价值扣除净负债与非普通股权益后，再除以股数。"),
      list(["情景","利润基数","假设 PE","PE 法 / 股","DCF 企业价值","DCF 股权价值","DCF / 股","终值现值占比"],
        r.scenarios.map((s,i)=>[bold(s.name),million(s.income),multiple(r.assumptions.scenarios[i].pe),
          number(s.pe_value),million(s.enterprise),million(s.equity),number(s.dcf_value),percent(s.terminal_share)])),
      ...r.scenarios.map(s=>details(s.name+" · 查看逐年现金流与折现",
        s.flows?.length ? list(["预测年次","企业自由现金流 FCFF","现值"],s.flows.map(x=>[x.year,million(x.fcff),million(x.pv)])) :
          missing(s.dcf_reason||s.reason||"缺少可用现金流。"),
        row(method("终值",million(s.terminal_value)),method("终值现值",million(s.terminal_pv)))))
    ],sub("金额按"+unit(r)+"，每股值按 "+r.identity.currency));
  }

  function normalization(r) {
    const n=r.normalized, forecast=r.estimate;
    return panel("利润口径",[
      div("val-facts",
        method("预测 PE",multiple(r.metrics.forward_pe.value)),
        method("正常化 PE",multiple(r.metrics.normalized_pe.value)),
        method("正常化净利率",percent(n.margin)),
        method("正常化归母净利 · "+unit(r),million(n.income))),
      sub("成长口径采用未来财年的预测归母净利。周期口径用最近 3 至 5 个可比连续财年的净利率中位数乘最新年度或滚动十二个月营收。"),
      sub("预测期末 ",forecast?.date||"未取得","　正常化样本 ",n.years?.join("、")||"不足"),
      ...[...new Set([n.reason,r.metrics.normalized_pe.reason,r.metrics.forward_pe.reason].filter(Boolean))].map(t=>sub(t))
    ],tag(styleName[r.assumptions.style],"info"));
  }

  function financials(r) {
    const items=[...r.history].reverse();
    const period=x=>[bold(x.date),sub(x.period+" · "+x.currency)];
    if(!items.length) return missing("没有可见的整表财报。请到数据质量页核对财报的期间和披露日期。");
    return stack(panel("收入与盈利质量",[
      list(["报告期","营收","营收增长","归母净利","利润增长","净利率","经营现金流 / 净利","归母权益","EBITDA"],
        items.map(x=>[period(x),million(x.revenue),percent(x.revenue_growth),million(x.net_income),
          percent(x.profit_growth),percent(x.margin),multiple(x.cash_conversion),million(x.equity),million(x.ebitda)])),
      sub("先核实利润增长是否伴随现金流改善，再核对会计准则、财务期间和合并范围。缺失或不可比时相关比率留空。")
    ],sub("金额按各表原币百万计")),
    panel("现金流与资本开支",[
      list(["报告期","经营现金流","现金流增长","资本开支","开支增长","开支 / 营收","经营现金流减开支","企业自由现金流 FCFF"],
        items.map(x=>[period(x),million(x.cfo),percent(x.cfo_growth),million(x.capex),percent(x.capex_growth),percent(x.capex_ratio),million(x.fcf),million(x.fcff)])),
      sub("经营现金流减资本开支可帮助评估扩产压力。DCF 单独使用企业自由现金流 FCFF。")
    ],sub("金额按各表原币百万计")),
    panel("披露口径",list(["报告期","准则","范围","原始单位乘数","本版公开 · 北京"],
      items.map(x=>[period(x),x.standard,scope(x.scope),number(x.source_unit),time(x.known)]))),
    normalization(r));
  }

  function paged(labels,items,render) {
    const node=div("stack"), size=15;
    function page(i) {
      const chunk=items.slice(i,i+size);
      node.replaceChildren(list(labels,chunk.map(render)));
      if(items.length<=size) return;
      const prev=btn("上一页",()=>page(i-size),"small"),next=btn("下一页",()=>page(i+size),"small");
      prev.disabled=i===0;
      next.disabled=i+size>=items.length;
      node.append(div("row end",prev,sub((i+1)+"–"+(i+chunk.length)+" / "+items.length),next));
    }
    page(0);
    return node;
  }
  function changes(r) {
    const names={revenue:"营收",net_income:"归母净利",equity:"归母权益",cfo:"经营现金流",
      capex:"资本开支",ebitda:"EBITDA",fcff:"FCFF",cash:"现金",debt:"债务",
      minority:"少数股东权益",preferred:"优先股",shares:"股数"};
    const amount=(x,currency,metric)=>[million(x),sub(metric==="shares" ? "百万股" : "百万 "+currency)];
    return panel("修订差异",r.changes.length ?
      paged(["类别 / 期末","指标","上一版","本版","调整额","两版公开时刻 · 北京"],
        [...r.changes].reverse(),x=>[
          [labels[x.kind],sub(x.date," ",x.period)],names[x.metric]||x.metric,
          amount(x.before,x.previous_currency,x.metric),amount(x.after,x.currency,x.metric),
          !x.comparable ? tag("口径有变","warn") : x.delta==null ? tag("缺值","warn") :
            bold((x.delta>0?"+":"")+million(x.delta)),[time(x.previous_known),sub("→ ",time(x.known))]]) :
      missing("当前截点未发现可见版本间的数值差异。"),
      sub("以百万为单位对齐乘数，口径变化或缺值时不计算调整额"));
  }
  function revisions(r) {
    const history=kind=>r.evidence.filter(x=>x.kind===kind).sort((a,b)=>Date.parse(b.known)-Date.parse(a.known));
    const tableFor=(kind,title,chosen)=>{
      const rows=history(kind);
      return panel(title,[
        sub("数值保留原始单位。请同时核对币种、单位乘数和财报口径。版本按公开时刻倒序排列。"),
        paged(["期末 / 版本","原始币种 / 乘数","营收","归母净利","FCFF","公开 / 采集 · 北京","来源与口径"],
          rows,x=>[
            [bold(x.date),sub(x.period||"预测 FY"," · 第 ",x.version," 版"),
              x.sha256&&x.sha256===chosen?.sha256?tag("本次选用","good"):null],
            [x.currency,sub("× ",number(x.unit))],number(x.revenue),number(x.net_income),number(x.fcff),
            [time(x.known),sub(time(x.collected))],
            [x.source,sub(x.standard," · ",scope(x.scope)),x.reason?sub(x.reason):null]])
      ],tag(rows.length+" 条可见记录"));
    };
    const selected=r.estimate;
    return stack(panel("本次预测",[
      selected ? [sub(stamp(selected)),div("val-facts",method("营收",number(selected.revenue)),
        method("归母净利",number(selected.net_income)),method("企业自由现金流",number(selected.fcff)),
        method("原始单位乘数",number(selected.unit))),sub(selected.source)] : missing("截点内没有选用的未来财年预测。"),
      sub("预测值与已披露财报分别展示。切换严格模式可以检查资料已公开、但本机尚未采集时的差异。")
    ],selected ? tag("第 "+selected.version+" 版","info") : null),
    changes(r),tableFor("estimate","预测修订",selected),tableFor("statement","财报修订",r.statement));
  }

  function evidence(r,exportButtons) {
    const facts=[
      ["证券编号",r.identity.id],["交易日",r.day],["可见截止",r.at],
      ["严格采集",r.strict?"是":"否"],["本机入库截止",r.vintage||"未限定"],
      ["版本入库时刻",r.imported||"演示数据"],["程序版本",r.version],
      ["整批数据",r.revision],["证据指纹",r.evidence_hash],["报告指纹",r.fingerprint]];
    return stack(panel("导出估值报告",[
      sub("Markdown 用于阅读，JSON 保留核验所需的原始数字、假设和指纹。导出内容可能包含个人来源，请妥善保管。"),
      row(...exportButtons),
      div("val-lock",facts.map(([label,x])=>div("",sub(label),h("code",null,x||"—")))),
      details("查看本次估值假设",h("pre",null,JSON.stringify(r.assumptions,null,2)))
    ]),panel("可见证据",[
      paged(["类别","日期 / 版本","首次公开 · 北京","本版公开 / 采集 · 北京","来源与许可","原始记录"],
        [...r.evidence].sort((a,b)=>Date.parse(b.known)-Date.parse(a.known)),x=>[
          labels[x.kind]||x.kind,[x.date,sub("第 ",x.version," 版")],time(x.first_known),[time(x.known),sub(time(x.collected))],
          [x.source,sub(x.license||"许可未记录"),x.reason?sub(x.reason):null],
          details("查看",short(x.sha256),h("pre",null,JSON.stringify(x,null,2)))])
    ],tag(r.evidence.length+" 条")));
  }

  function assumptions(model) {
    const forecastYears=input(model.years,{type:"number",min:1,max:10,step:1,required:true,id:"val-years"});
    const columns=[
      ["growth","FCFF 年增速","%",-100,100],
      ["wacc","折现率 WACC","%",0,100],
      ["terminal","永续增长率","%",-100,10],
      ["pe","市盈率 PE","倍",0,500]
    ];
    const names=["悲观","基准","乐观"];
    const fields=model.scenarios.map((s,i)=>Object.fromEntries(columns.map(([key,label,u,min,max])=>{
      const value=u==="%" ? +(s[key]*100).toPrecision(14) : s[key];
      const ctl=input(value,{type:"number",required:true,min,max,step:"any",id:"val-"+i+"-"+key,
        "aria-label":names[i]+label+"（"+u+"）"});
      ctl.oninput=()=>ctl.setCustomValidity("");
      return [key,ctl];
    })));
    let invalid;
    function accepts(ctl) {
      if(ctl.validity.valid) return true;
      invalid=ctl;
      return false;
    }
    const read=()=>{
      if(!accepts(forecastYears)) return;
      const scenarios=[];
      for(const group of fields) {
        const values={};
        for(const [key,,u,min] of columns) {
          const ctl=group[key], val=ctl.valueAsNumber;
          ctl.setCustomValidity(val<=min?"数值需要大于 "+min+"。":
            key==="terminal"&&val>=group.wacc.valueAsNumber?"永续增长率需要低于本情景折现率。":"");
          if(!accepts(ctl)) return;
          values[key]=u==="%" ? +(val/100).toPrecision(14) : val;
        }
        scenarios.push(values);
      }
      return {style:model.style,years:forecastYears.valueAsNumber,scenarios};
    };
    const config=list(["情景",...columns.map(([,label,u])=>label+"（"+u+"）")],fields.map((group,i)=>
        [bold(names[i]),...columns.map(([key,label,u])=>[h("label",{class:"val-mobile",htmlFor:group[key].id},label+"（"+u+"）"),group[key]])]));
    const box=div("val-assume",
      div("row between",bold("三种情景共用同一预测期"),
        h("label",{class:"row"},plain("预测年数","caption"),forecastYears)),
      config,
      sub("百分比按数值填写，例如 10 代表 10%。有可用的首年 FCFF 预测时，增速从次年起生效。永续增长率必须低于本情景折现率。"));
    return {box,read,explain:()=>invalid.reportValidity()};
  }
  function scenarioPage(r,editor) {
    const disabled=[...new Set(r.scenarios.map(s=>s.reason).filter(Boolean))];
    return stack(div("val-compare",chart(r),sensitivity(r)),
      disabled.length ? warning(disabled.map(x=>div("",x))) : null,
      editor,normalization(r),bridge(r));
  }

  function verifyReport() {
    const file=input("",{type:"file",accept:".json,application/json","aria-label":"选择估值 JSON 报告"});
    const output=h("div",{role:"status"});
    file.onchange=()=>output.replaceChildren();
    const verify=btn("复核 JSON",async()=>{
      const selected=file.files[0];
      output.replaceChildren();
      if(!selected) return output.append(warning("请选择已导出的估值 JSON 报告。"));
      if(selected.size>6*1024*1024) return output.append(warning("报告超过 6 MiB，请用估值指南中的 --verify 命令离线复核。"));
      const current=()=>file.isConnected&&selected===file.files[0];
      let report_text;
      try {report_text=new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer())}
      catch {if(current()) output.append(warning("无法读取文件，请选择 UTF-8 编码的 JSON。"));return}
      if(!current()) return;
      output.append(sub("正在按原始版本和假设重新计算…"));
      try {
        const check=await api("valuation.verify",{report_text});
        if(!current()) return;
        output.replaceChildren(check.verified ? div("note",row(bold("已按原版本重算一致"),check.id,check.day,
          "报告 ",short(check.fingerprint),"批次 ",short(check.revision))) : warning("复核未通过，请检查原始文件和数据版本。"));
      } catch(e) {
        if(current()) output.replaceChildren(warning("报告复核未通过。"+e.message));
      }
    });
    const box=details("复核已导出的报告",sub("选择当前模式的原始 JSON 文件。超过 6 MiB 请按指南使用 --verify。复核读取报告中的数据版本、时点和假设，不会修改下方估值。"),
      row(file,verify),output);
    box.className="val-verify";
    return box;
  }
  function queryControls(ctx,versions) {
    const today=time(new Date()).slice(0,10);
    const initial=ctx.demo ? "2026-06-12" : today;
    const q=input(ctx.demo ? "GROWTH" : "",{id:"val-query",required:true,placeholder:"证券代码、名称或稳定编号",
      autocomplete:"off",maxLength:100});
    const style=select(Object.entries(styleName),"growth",{id:"val-style"});
    const day=input(initial,{id:"val-day",type:"date",required:true});
    const at=input(ctx.demo?"2026-06-13T06:00:00":time(new Date()).replace(" ","T"),
      {id:"val-at",type:"datetime-local",step:1,required:true});
    const collected=input("",{type:"checkbox",id:"val-strict"});
    const strict=h("label",{class:"row muted"},collected,"仅用当时已采集的资料");
    const revision=select([["","最新可用批次"],...versions.revisions.map(x=>
      [x.revision,time(x.imported)+" · "+x.count+" 条 · "+x.revision.slice(0,12)])],"",{id:"val-revision"});
    const vintage=input("",{type:"datetime-local",step:1,id:"val-vintage"});
    const versionDetails=ctx.demo?null:details("回看历史批次",div("grid2",
      field("个人资料批次 · 入库时间为北京时刻",revision),
      field("本机入库截止 · 北京时间",vintage)),
      sub("留空可见截止范围内的最新批次。选择指定批次时，入库时间也要满足截止条件。"));
    function params() {
      if(!ctx.demo && !vintage.validity.valid) versionDetails.open=true;
      for(const ctl of [q,day,at,vintage]) if(!ctl.reportValidity()) return;
      if(!q.value.trim()) {toast("请输入证券编号或代码。","error");q.focus();return}
      const p={q:q.value.trim(),day:day.value,at:local(at.value),strict:collected.checked};
      if(!ctx.demo&&revision.value) p.revision=revision.value;
      if(!ctx.demo&&vintage.value) p.vintage=local(vintage.value);
      return p;
    }
    return {q,style,day,at,collected,strict,versionDetails,params};
  }

  register("valuation",async ctx=>{
    const root=div("valuation stack");
    const versions=ctx.demo ? {revisions:[]} : await api("valuation.list");
    const verifier=verifyReport();
    const sources=row(template(),btn("前往数据质量",()=>go("quality"),"small"));
    if(!ctx.demo&&!versions.revisions.length) {
      root.append(panel("准备个人财务数据",[
        div("note","先下载估值模板，用有权使用的财报、预测和原始收盘价替换模拟记录。"),
        sub("在数据质量页预览并保存完整 JSON 批次，再回到本页选择估值口径。只导入行情或分散的财务指标无法复原整表。"),
        sources,verifier
      ]));
      return root;
    }
    let epoch=0,current=null,model=null,tab=0,open=false;
    const query=queryControls(ctx,versions);
    const {q,style,day,at,collected}=query;
    let followDay=true;
    at.oninput=()=>{followDay=false};
    const notice=h("div",{role:"status",hidden:true,class:"note caution"});
    const result=div("stack");
    const calculate=btn("重算估值",()=>run(),"primary");
    const presets=ctx.demo ? row(...[["成长股","growth"],["周期股","cycle"],["修订对照","growth",true]]
      .map(([label,choice,replay])=>btn(label,()=>{
        q.value=choice.toUpperCase();
        style.value=choice;
        day.value="2026-06-12";
        at.value=replay?"2026-06-12T10:30:00":"2026-06-13T06:00:00";
        collected.checked=false;
        followDay=!replay;
        tab=replay ? 2 : 0;
        open=false;
        return run(true);
      },"small"))) : null;
    const toolbar=panel("按历史截点估值",[
      div("val-query",field("证券或别名",q),field("利润口径",style),
        field("交易日",day),field("可用截止 · 北京时间",at),calculate),
      div("row between",query.strict,presets),query.versionDetails,verifier,notice
    ],ctx.demo ? [tag("模拟数据","info"),template()] : sources);

    function markDirty(message) {
      epoch++;
      notice.textContent=message;
      notice.hidden=false;
      result.querySelectorAll(".val-export").forEach(node=>node.disabled=true);
      result.querySelectorAll(".val-state").forEach(node=>{node.hidden=false});
    }
    toolbar.addEventListener("input",e=>{
      if(!verifier.contains(e.target)) markDirty("查询条件有变化，请重算估值。更换证券或利润口径会重置情景假设。");
    });
    q.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing) calculate.click()};
    day.onchange=()=>{
      if(!day.value||!followDay) return;
      const stamp=new Date(day.value+"T00:00:00Z");
      if(ctx.demo) stamp.setUTCDate(stamp.getUTCDate()+1);
      if(Number.isFinite(stamp.getTime())) at.value=ctx.demo ?
        stamp.toISOString().slice(0,10)+"T06:00:00" : dayEnd(day.value);
    };
    function exportReport(r) {
      const name="valuation-"+(ctx.demo?"demo-":"")+r.identity.id.replace(/[^\w.-]/g,"_")+"-"+r.day;
      return [btn("导出 Markdown",()=>download(name+".md",r.markdown),"val-export"),
        btn("导出 JSON",()=>download(name+".json",r.json_text),"val-export"),
        btn("选择报告复核",()=>{verifier.open=true;verifier.querySelector("input").focus()})];
    }
    function show(r,params) {
      current=params;
      model=assumptions(r.assumptions);
      const status=tag("待重算","warn val-state");
      status.hidden=true;
      const changed=div("note caution val-state","假设或条件已变更，重算后更新结果。");
      changed.hidden=true;
      model.box.addEventListener("input",()=>markDirty("假设有变化，点击「应用假设」后更新结果。"));
      const editor=details(row(bold("调整情景假设"),sub("预测 "+r.assumptions.years+" 年 · 基准 WACC "+
        percent(r.assumptions.scenarios[1].wacc)+" · 永续增长 "+percent(r.assumptions.scenarios[1].terminal))),
        model.box,changed,
        row(btn("应用假设",()=>run(),"primary"),btn("还原假设",()=>run(true))),
        sub("情景参数仅用于独立研究。模型计算结果不构成目标价或 Z 哥操作指令。"));
      editor.className="val-editor panel";
      editor.open=open;
      editor.ontoggle=()=>{if(editor.isConnected) open=editor.open};
      const tabs=div("tabs");
      const content=div("stack");
      const panes=[["估值与情景",()=>scenarioPage(r,editor)],
        ["盈利与现金流",()=>financials(r)],["预测与修订",()=>revisions(r)],
        ["证据与导出",()=>evidence(r,exportReport(r))]];
      const controls=panes.map(([name,build],i)=>{
        const pane=build();
        content.append(pane);
        return btn(name,()=>{
          tab=i;
          controls.forEach((b,j)=>{
            b.classList.toggle("active",i===j);
            b.setAttribute("aria-pressed",String(i===j));
            content.children[j].hidden=i!==j;
          });
        });
      });
      tabs.append(...controls,status);
      controls[tab].click();
      const context=sub(styleName[r.assumptions.style]," · ",r.day," · 北京 ",time(r.at),
        r.strict?" · 已采集":" · 已公开"," · 批次 ",short(r.revision));
      result.replaceChildren(overview(r),
        ...(r.warnings.length ? [warning(h("details",{open:r.warnings.length<4},
          h("summary",null,"待核事项与反证 · "+r.warnings.length),
          h("ul",null,r.warnings.map(x=>h("li",null,x)))))] : []),
        div("row between",tabs,context),content,
        sub("当前为独立估值练习。情景价值随假设变化，不构成目标价或交易指令。"));
    }
    async function run(reset=false) {
      const params=query.params();
      if(!params) return;
      const keep=!reset&&current?.q===params.q&&current?.assumptions.style===style.value;
      if(keep) {
        params.assumptions=model.read();
        if(!params.assumptions) {
          open=true;
          result.querySelector(".val-editor").open=true;
          result.querySelector(".tabs button").click();
          model.explain();
          return;
        }
      } else params.assumptions={style:style.value};
      markDirty("正在核对可见资料并重算估值…");
      const seq=epoch;
      try {
        const r=await api("valuation.run",params);
        if(seq!==epoch) return;
        show(r,params);
        notice.hidden=true;
      } catch(e) {
        if(seq!==epoch) return;
        notice.textContent=e.message+" 请核对证券、时间截点及本机数据批次。";
        if(!e.shown) throw e;
      }
    }
    root.append(toolbar,result);
    if(ctx.demo) await run(true);
    else result.append(div("note","请输入稳定编号或证券代码。美股收盘通常在次日北京时间可见，请同时核对交易日和可用截止时刻。"));
    return root;
  });
})();
