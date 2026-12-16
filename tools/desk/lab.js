(() => {
  "use strict";
  const {api,h,btn,field,select,input,table,panel,tag,confirm,go,fmt,pct,row,div,stack,plain,register}=Desk;
  const {listing}=Desk.reportTools;
  const text=(...s)=>div("sub",...s), b=s=>h("b",null,s), grid=(...s)=>div("lab-grid",...s);
  const card=(label,value,note)=>div("lab-fact",text(label),b(value),text(note));
  const fold=(label,body,open=false)=>h("details",{class:"lab-fold",open},h("summary",null,label),body);
  const tick=()=>input("",{type:"checkbox"}), file=()=>input("",{type:"file",accept:".csv,text/csv"});
  const date=(d="")=>input(d,{type:"date"});
  const blank=(message)=>div("note caution",message);
  const noteRef=x=>h("a",{href:"/zettaranc-research/"+x.link,target:"_blank",rel:"noopener"},x.ref);
  const explain=s=>s.replaceAll("True","符合").replaceAll("False","不符");
  function downloads(key,r){
    const save=(ext,data)=>{
      const url=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
      h("a",{href:url,download:"Z-"+key+"-"+(r.day||r.as_of||"review")+"."+ext}).click();
      setTimeout(()=>URL.revokeObjectURL(url),2000);
    };
    return row(btn("导出 Markdown",()=>save("md",r.markdown)),btn("导出 JSON",()=>save("json",JSON.stringify(r,null,2))));
  }
  async function read(f){
    const data=f.files[0];
    if(!data)return "";
    if(data.size>6000000)throw Error("单份文件超过 6 MB，请使用命令行。");
    return data.text();
  }
  function collect(fields){
    const o={};
    for(const [k,v] of Object.entries(fields)){
      if(v.type==="checkbox")o[k]=v.checked;
      else if(v.value.trim())o[k]=v.value.trim();
    }
    return o;
  }
  function studyView(r){
    const g=r.gates, prices=r.valuation.scenarios;
    const cases=table(["历史日","阶段","信号","次开","第 20 日收盘","区间毛收益"],
      r.cases.map(x=>[x.day,x.stage,x.signal,x.start,x.end,pct(x.gross)]));
    const variants=table(["口径","当日有效信号","失效线","未满足或缺证据的 B1 条件"],
      r.variants.map(x=>[x.label,x.name,fmt(x.line,3),Object.keys(x.checks.B1).filter(k=>!x.checks.B1[k]).join("、")||"均满足"]));
    const scenario=table(["情景","每股收益","假设倍数","估算价值","与现价差距"],
      prices.map(x=>[x.name,fmt(x.eps),fmt(x.multiple),fmt(x.value),pct(x.gap)]));
    const extras={8:r.variants.length?variants:null,9:r.cases.length?cases:null,12:prices.length?scenario:null};
    return stack(panel(r.symbol+"  ·  "+r.day,stack(
      row(tag(r.source,r.demo?"warn":"info"),b(fmt(r.price,3)+" "+r.currency),text(r.basis,"  ·  ",r.at)),
      div("lab-facts",card("长期配置",g.allocation,r.cycle.stage),card("量价形态",g.shape,"形态防线 "+fmt(g.line,3)),
        card("市场环境",g.environment,"行业相对 "+fmt(g.relative)+" 个百分点"),card("个人计划",g.budget,"浮动 "+pct(r.position.pnl_pct))),
      g.passed?div("note","可进入模拟观察，等待后续行情。"):blank("暂停新增模拟仓　"+g.reasons.join(" · ")),
      text(r.receipt||(r.recorded?"原始登记　"+r.recorded:r.registration)),text("数据批次 ",r.revision.slice(0,14),"　研究指纹 ",r.fingerprint.slice(0,14))),downloads("study",r)),
      panel("逐项核对 · 15 项",div("lab-sections",r.sections.map((x,i)=>fold(
        String(i+1).padStart(2,"0")+"　"+x.title,stack(div("",explain(x.fact)),extras[i],div("note caution",explain(x.counter)),
          text("依据　",x.source)),[1,2,4,10].includes(i))))),
      panel("数据出处与截点",stack(table(["证券","根数","起始日","末日"],Object.entries(r.checks).map(([k,v])=>[k,v.count,v.start||"—",v.end||"—"])),
        r.sources.length?fold("披露、修订和采集记录",listing(["类型","资料日","首次可用或修订","采集","来源"],r.sources,
          x=>[x.kind,x.date,x.known,x.collected||"—",x.source])):text("需区分资料日期和实际采集时间。"))),
      panel("知识出处与反证",r.references.length?stack(r.references.map(x=>div("lab-source",row(noteRef(x),b(x.topic)),div("",x.claim),text(x.counter)))):
        text("截点内缺可核对的纪要。"),btn("查阅完整体系",()=>go("lab",{tab:"method",day:r.day}))));
  }
  async function study(ctx){
    const demo=ctx.demo, out=stack(), controls={}, loaded=demo?[]:(await api("lab.sources")).pools;
    const source=select([["csv","本地 CSV"],...(loaded.length?[["pool","已有股票池"]]:[]),
      ["quality","质量中心已存批次"],["live","联网日线"]],loaded.length?"pool":"csv");
    const saved=select(loaded.map((x,i)=>[i,x.name+" · "+x.symbol]),0);
    const q=input(ctx.params.q||"",{placeholder:"如 000660.KS 或 SK 海力士"}), day=date(demo?"2026-06-12":"");
    const stock=file(),index=file(),industry=file(), strict=tick(), record=tick();
    const bench=input("",{placeholder:"同市场基金"}),sector=input("",{placeholder:"行业 ETF"});
    const basis=select([["split","拆股调整"],["raw","原始价"],["total","总回报"],["qfq","沪深前复权"]],"split");
    const asset=select([["stock","股票"],["etf","ETF"]],"stock");
    const product=select([["other","其他行业"],"DRAM","NAND","HBM"],demo?"DRAM":"other");
    const box=div("stack"), params=div("stack"), status=text("");
    const fields=items=>grid(items.map(([k,label])=>field(label,controls[k]=input("",{type:"number",step:"any"}))));
    const portfolio=fields([["cost","持仓均价"],["shares","股数 · 空仓填 0"],["nav","组合净值"],["stop","个人防线"],
      ["risk_pct","风险预算 %"],["cap_pct","单股上限 %"],["used_risk","其他风险金额"],["overlap","间接市值"],["lot","每手股数"]]);
    const ops=fields([["asp","均价变化 %"],["volume","出货变化 %"],["inventory","库存变化 %"],["eps","每股收益"],
      ["forecast","预测每股收益"],["cash","现金流/利润 %"],["margin","净利率 %"]]);
    const independent=fields([["global_return","全球参照 20 日变化 %"],["pe","情景估值倍数"]]);
    const words=grid([["advantage","竞争优势"],["contrary","反面证据"],["evidence_source","依据与日期"]].map(
      ([k,l])=>field(l,controls[k]=input("",{maxLength:300}))));
    const at=input("",{type:"datetime-local"});
    function pick(){const v=loaded[+saved.value];if(v){q.value=v.symbol;day.value=v.day}}
    saved.onchange=pick;
    function refresh(){
      const mode=demo?"demo":source.value,pool=mode==="pool",batch=mode==="quality"||demo;
      if(pool)pick();
      box.replaceChildren(grid(demo?field("教学证券",input("900091.SH",{readOnly:true})):field("来源",source),
        demo?null:pool?field("已导入的股票池",saved):field("证券代码或名称",q),
        field("资料日 · 当地",day,demo?"内置模拟批次":"空白取文件末日或最近可用日"),
        field("研究产品",product)),
        ...(demo||pool?[]:[grid(field("市场基准",bench),field("行业参照",sector),batch?null:field("类型",asset))]));
      if(mode==="csv")box.append(grid(field("标的 CSV",stock),field("基准 CSV",index),field("行业 CSV",industry),field("价格口径",basis)),
        text("日线表头 date,open,high,low,close,volume。只给标的也能研究形态，缺失项单列。"));
      if(mode==="live")box.append(blank("沪深使用腾讯前复权，港美使用 Yahoo。韩国请使用本地资料。仅在确认后查询。"));
      if(batch)box.append(row(field("严格采集",strict),text("按当时可见且已采集的版本研究。")));
      params.replaceChildren(fold("行业、盈利和估值假设",stack(batch?text("经营数据来自资料批次。可补充情景和竞争依据。"):ops,
          independent,words)),fold("持仓成本与风险预算",stack(text("同币种同口径，无持仓或其他占用时请输入 0。"),portfolio)),
          fold("调整资料截止时刻",field("北京时间",at)));
      out.replaceChildren();
    }
    source.onchange=refresh;refresh();
    async function calculate(){
      const mode=demo?"demo":source.value;
      const body={day:day.value,product:product.value,mode,...collect(controls)};
      if(at.value)body.at=at.value+"+08:00";
      if(!demo)Object.assign(body,{q:q.value,benchmark:bench.value,sector:sector.value,asset:asset.value});
      if(mode==="csv")Object.assign(body,{stock_csv:await read(stock),market_csv:await read(index),sector_csv:await read(industry),basis:basis.value});
      if(mode==="pool")body.pool=loaded[+saved.value].id;
      if(mode==="quality"||demo)body.strict=strict.checked;
      if(mode==="live"){
        if(!await confirm("联网查询行情","向相应行情源发送标的、基准及行业参照代码与日期。请确认使用权限。","查询"))return;
        body.online=true;
      }
      if(!demo&&record.checked){
        if(!await confirm("封存本次模拟判断","本机保存当日完整报告、手录资料与后续日线，同股同日保留首份判断，个人预算只用于筛查，模拟资金独立结算。","确认登记"))return;
        body.record=body.confirmed=true;
      }
      if(!box.isConnected&&!demo)return;
      status.textContent="正在核对资料…";out.replaceChildren();
      try{const r=await api("lab.study",body);out.append(studyView(r));status.textContent="完成 · "+r.day}
      catch(e){status.textContent="未生成报告";throw e}
    }
    const form=panel("输入研究对象",stack(box,params,div("row between",row(btn("生成研究报告",calculate,"primary"),status),
      demo?tag("教学数据 · 不写个人账本","warn"):field("同时登记模拟判断",record))));
    if(demo)await calculate();
    return stack(form,out);
  }
  async function method(ctx){
    const term=input(ctx.params.term||"曼城",{maxLength:80}),day=date(ctx.params.day||""),strict=tick(),out=stack();
    async function search(){
      const r=await api("lab.method",{term:term.value,day:day.value,strict:strict.checked});
      const parts=(xs,content)=>xs.length?xs.map(content):text("当前范围没有记录。");
      out.replaceChildren(panel("按资料日查证",stack(div("",r.summary),r.warnings.map(text=>div("note",text))),downloads("method",r)),
        panel("决策与调整依据",stack(parts(r.decisions,x=>fold(x.topic+" · "+x.ref,stack(
          row(tag(x.layer),noteRef(x)),b(x.claim),div("",x.trigger),blank(x.counter),text(x.excerpt)))))),
        panel("战法条件与失效",stack(parts(r.tactics,x=>fold(x.name,stack(row(tag(x.layer),text(x.scope)),
          div("",x.condition),blank(x.failure),text(x.refs.join(" / "))))))),
        panel("观点变化",stack(parts(r.changes,x=>div("lab-source",row(noteRef(x),b(x.topic)),div("",x.claim),text(x.trigger),text(x.counter))))),
        panel("逐字命中的纪要",stack(parts(r.mentions,x=>div("lab-source",noteRef(x),div("",x.excerpt))))));
    }
    await search();
    return stack(panel("查投资体系与原始记录",stack(grid(field("关键词",term),field("截至资料日",day),field("严格资料日",strict)),
      row(btn("检索",search,"primary"),["完整体系","曼城","B1","B2","B3","失败"].map(k=>btn(k,()=>{term.value=k==="完整体系"?"":k;return search()}))))),out);
  }
  async function history(ctx){
    const out=stack(),bars=file(),pool=file(),source=input(""),basis=input(""),start=date(),split=date(),end=date(),flags=tick();
    const fee=input("5",{type:"number"}),slip=input("5",{type:"number"}),tax=input("0",{type:"number"}),hold=input("20",{type:"number"});
    const names=["基准持有","行业龙头","单纯低 J","完整 B1","市场环境","行业强度","破位退出","动态仓位","质量估值"];
    const view=(s,label)=>fold(label+"　"+s.first+" — "+s.last,stack(
      text("候选 "+s.candidates+" 次 · B1 "+s.b1+" 次 · 到期 "+s.mature_b1+" 次 · 统一成本"),
      table(["组别","成交","净收益","相对基准","回撤","持现","费用","未结"],Object.entries(s.groups).map(([key,x],i)=>
        [key+" "+names[i],x.trades,pct(x.net_pct),pct(x.excess_pct),pct(x.drawdown_pct),pct(x.cash_pct),pct(x.costs_pct),x.unknown])),
      fold("逐项贡献 · 后组减前组",table(["组别","净变化（百分点）","回撤差","持现差","成交数差"],Object.entries(s.contributions).map(([k,v])=>
        [k,fmt(v.net_pct),fmt(v.drawdown_pct),fmt(v.cash_pct),v.trades]))),
      ...[["failures","失败"],["rejections","淘汰"],["missing","缺资料"]].map(([key,title])=>
        fold(title+"样本",listing(["日期","证券","原始状态","筛查记录"],s[key],x=>[x.date,x.symbol,x.state,x.reason])))),label==="时间留出");
    async function compute(){
      const body={fee_bps:+fee.value,slippage_bps:+slip.value,sell_tax_bps:+tax.value,horizon:+hold.value,require_flags:flags.checked};
      if(!ctx.demo)Object.assign(body,{prices:await read(bars),pool:await read(pool),source:source.value,basis:basis.value,
        start:start.value,test_start:split.value,end:end.value});
      if(!ctx.demo&&!out.isConnected)return;
      out.replaceChildren();
      const r=await api("lab.history",body);
      out.append(panel("统一假设",stack(text(r.plan.source," · ",r.plan.basis," · ",r.sha256.slice(0,14)),r.warnings.map(x=>text(x))),downloads("cohort",r)));
      for(const [key,m] of Object.entries(r.markets))
        out.append(panel(key+" · "+m.benchmark,stack(text(m.ids+" 个身份，"+m.absent+" 个无价格。缺失收益显示为 —。"),
          view(m.test,"时间留出"),view(m.train,"校准期"))));
    }
    if(ctx.demo)await compute();
    return stack(panel("九组对照实验",stack(ctx.demo?tag("模拟股票池","warn"):stack(grid(field("价格面板 CSV",bars),field("历史成分 CSV",pool),
      field("资料来源",source),field("价格口径",basis)),grid(field("校准起始",start),field("留出起始",split),field("截止",end))),
      grid(field("持有交易日",hold),field("单边手续费 · 基点",fee),field("滑点 · 基点",slip),field("卖出税 · 基点",tax)),
      row(btn("运行九组实验",compute,"primary"),field("要求交易状态",flags),h("a",{href:"/docs/cohorts.md",target:"_blank"},"输入与计算说明")))),out);
  }
  async function book(ctx){
    const out=stack(),original=stack();
    async function show(){
      const r=await api("lab.paper"), a=r.automatic;
      const switcher=a?panel("收盘后自动登记",stack(row(tag(a.enabled?"已开启":"已关闭",a.enabled?"good":""),
        btn(a.enabled?"停用登记":"启用登记",async()=>{
          if(await confirm("调整个人收盘登记",a.note,"确认")){
            await api("lab.automatic",{enabled:!a.enabled,confirmed:true});await show();
          }
        }),btn("查看收盘计划",()=>go("automation"))),text(a.note))):null;
      out.replaceChildren(...[switcher,panel("模拟判断 · "+r.count+" 条",stack(text(ctx.demo?"仅演示流程，不写入个人数据":"按本机登记时刻区分前瞻和补录。模拟不下单。"),
        r.books.map(x=>div("lab-facts",card(x.market+" · "+x.mode,fmt(x.equity),x.currency+" 权益"),
          card("模拟净收益",pct(x.net_pct),"费用 "+fmt(x.fees)),card("回撤",pct(x.drawdown_pct),"现金 "+fmt(x.cash)),
          card("已完成",x.completed+" / "+x.count,"同窗超额 "+fmt(x.matched_excess_pct)+" 个百分点"))),
        listing(["日期","证券","类型","信号","原因","防线","状态","净收益","超额（百分点）"],r.rows,
          x=>[x.date,x.has_research?btn(x.symbol,async()=>{
            const study=await api("lab.saved",{fingerprint:x.source});
            original.replaceChildren(studyView(study));original.scrollIntoView({block:"start"});
          },"text"):x.symbol,x.mode,x.signal||"—",x.reason,fmt(x.stop),x.status,pct(x.net_pct),fmt(x.excess_pct)],
          "尚未登记。回到一键研究生成第一份个人报告，勾选同时登记模拟判断。")),downloads("paper",r))].filter(Boolean));
    }
    await show();return stack(out,original);
  }
  register("lab",async ctx=>{
    const tabs=[["study","一键研究",study],["method","投资体系与战法",method],["history","九组实验",history],["paper","模拟账本",book]];
    const active=tabs.find(x=>x[0]===ctx.params.tab)||tabs[0];
    const bar=div("lab-tabs",tabs.map(([key,name])=>btn(name,()=>go("lab",{tab:key}),active[0]===key?"primary":"")));
    return div("lab stack",bar,await active[2](ctx));
  });
})();
