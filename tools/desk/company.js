(() => {
  "use strict";
  const {api,h,btn,field,select,input,table,panel,tag,confirm,go,fmt,pct,row,div,stack,plain,register,empty}=Desk;
  const text=(...s)=>div("sub",...s), bold=s=>h("b",null,s), grid=(...s)=>div("gp-grid",...s);
  const money=v=>v==null?"—":fmt(v/1e6,1);
  const fold=(title,body,open=false)=>h("details",{class:"lab-fold",open},h("summary",null,title),body);
  const alert=s=>div("note caution",s);
  const link=(url,label)=>url&&/^https:\/\//.test(url)?h("a",{href:url,target:"_blank",rel:"noopener noreferrer"},label):plain(label);
  const card=(title,value,hint)=>div("lab-fact",text(title),bold(value),text(hint));
  const test=(r)=>r===true?tag("符合","good"):r===false?tag("不符","warn"):tag("缺项","info");
  const save=(name,data)=>{
    const url=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
    h("a",{href:url,download:name}).click();setTimeout(()=>URL.revokeObjectURL(url),2000);
  };
  const output=(r,documentText)=>{
    const base=r.symbol+"-"+r.day;
    const csv=async kind=>{
      const {symbol,content}=await api("global215.csv",{q:r.symbol,batch:r.batch,kind,day:r.day});
      save(symbol+"-"+r.day+".csv",content);
    };
    return row(btn("导出中文报告",()=>save(base+".md",r.markdown),"quiet"),
      btn("导出 JSON",()=>save(base+".json",documentText),"quiet"),
      r.rows?btn("标的 CSV",()=>csv("quotes"),"quiet"):null,
      r.market_rows?btn("基准 CSV",()=>csv("market"),"quiet"):null);
  };
  function accountTable(list){
    return table(["报告期","币种","营业收入","同比","毛利率","营业利润率","归属普通股净利","稀释 EPS","经营现金","自由现金","存货","周转天数","研发率","ROE","资产负债率"],
      list.slice().reverse().map(x=>[x.period,x.currency,money(x.sales),pct(x.year_pct),pct(x.gross_pct),pct(x.op_pct),money(x.common),
        fmt(x.eps),money(x.ocf),money(x.fcf),money(x.inventory),fmt(x.inventory_days,1),pct(x.rd_pct),pct(x.roe),pct(x.leverage)]));
  }
  function forecasts(list){
    if(!list.length)return text("没有适用这一资料日的预期。请保留新批次，之后可查看同一目标期的变化。");
    const known=list.filter(x=>x.actual!=null||x.prior!=null);
    const pending=list.filter(x=>x.actual==null&&x.prior==null);
    return stack(pending.length?table(["来源","预测期","币种","收入预期（百万）","EPS 低值","EPS 均值","EPS 高值","EPS 人数","7 天前","30 天前","60 天前","90 天前","30 天绝对变化","30 天修订","上调 / 下调","上批 EPS","两批变动","远期 PE","模型偏离"],
      pending.map(x=>[x.provider,x.target,x.currency,money(x.sales),fmt(x.low),fmt(x.eps),fmt(x.high),x.analysts??"—",
        fmt(x.eps_7),fmt(x.eps_30),fmt(x.eps_60),fmt(x.eps_90),fmt(x.change30),pct(x.revision30),(x.up??"—")+" / "+(x.down??"—"),fmt(x.prior_batch),fmt(x.change_batch),fmt(x.forward_pe),pct(x.model_delta)])):null,
      known.length?fold("历史盈利与预期差",table(["截至","币种","预期","实际","每股差额"],known.map(x=>[x.target,x.currency,fmt(x.prior),fmt(x.actual),fmt(x.surprise)])),true):null,
      text("预期为数据源当次展示值。历史盈利可能经过调整，和法定稀释 EPS 分开看。公司业绩预告、机构预测也分别列示。"));
  }
  function model(r){
    const m=r.model,b=m.bridge;
    if(!m.scenarios.length)return text(r.asset==="ETF"?"ETF 优先查持仓与重叠风险。":"信息不足、跨期回看或出现冲突。请查看缺项与反证。");
    return stack(text("模型以 "+m.period+" 为基期，金额用百万 "+m.currency+"，每股价格用 "+r.identity.currency+
         "。股数采用"+m.share_basis+"。"+(m.fx_day?"汇率日 "+m.fx_day+"，折算 "+fmt(m.fx,5)+"。":"")),
      m.share_sensitivity?div("note caution",stack("股本需要核对 · 以下估值只作敏感性比较，暂停用于新增",
        text("年报稀释加权 "+fmt(m.share_sensitivity.weighted,0)+" 股，年末比它变化 "+pct(m.share_sensitivity.difference)+"。保持利润、估值倍数和汇率相同。"),
        table(["股数口径","股数","预测每股盈利","情景估值"],[["模型预测",fmt(m.share_sensitivity.projected,0),fmt(m.share_sensitivity.projected_eps),fmt(m.share_sensitivity.projected_value)],
          ["按年末数量",fmt(m.share_sensitivity.closing,0),fmt(m.share_sensitivity.closing_eps),fmt(m.share_sensitivity.closing_value)]]))):null,
      b?.months?text("截至 "+b.through+" 已披露 "+b.months+" 个月，收入 "+money(b.reported)+"、净利 "+money(b.earned)+
        "。剩余期间参照"+b.basis+" "+money(b.reference)+"，仅对未披露部分施加假设。"):null,
      b?.fixed_months?.length?text("另有 "+b.fixed_months.length+" 个月收入已披露，合计 "+money(b.fixed_sales)+"。对应利润仍为估计。"):null,
      grid(card("价格隐含 EPS",fmt(m.implied_eps),m.currency+" · 给定倍数"),card("所需净利率",pct(m.implied_margin),"按基准收入反推"),
        card("基期 PE",fmt(m.trailing_pe),"当期收盘价 ÷ 年度稀释 EPS")),
      table(["目标财年","全年收入变化","剩余收入","全年收入","净利率","净利润","EPS","假设 PE","估值","与现价差距"],
        m.scenarios.map(x=>[x.name,pct(x.rate),money(x.remaining),money(x.sales),pct(x.margin),money(x.income),fmt(x.eps),fmt(x.pe),fmt(x.quote_value),pct(x.change)])),
      m.cash_sensitivity?fold("现金流折现敏感性",stack(
        text("将自由现金流按基准增速外推五年，以期末永续价值折现。未单独演算净借款、非经营资产或资本结构，只作压力参照。"),
        table(["折现率","原币每股","交易币每股","终值占比"],m.cash_sensitivity.map(x=>[pct(x.discount),fmt(x.local),fmt(x.quote),pct(x.terminal_pct)])))):null,
      text("压力与改善的倍数分别较基准降、升 20%。现金流折现将同一增速用于全年自由现金流。三种情景是可编辑假设，不代表市场预测。"));
  }
  // 地址栏只放指纹。服务端用本机资料、原参数和日期重新核验完整报告。
  Desk.companyStudy=(q,pack)=>{
    const ref=pack.handoff, r=JSON.parse(pack.document);
    if(!ref||q!==ref.symbol||r.fingerprint!==ref.fingerprint||!pack.audit.ok)
      throw Error("请先核对公司报告及复算结果。");
    sessionStorage.setItem("company-"+ref.fingerprint,JSON.stringify(ref));
    go("lab",{q,batch:r.batch,day:r.signal.last,review:r.fingerprint});
  };
  function view(r,pack){
    const audit=pack.audit;
    const t=r.signal;
    const fact=(title,field)=>card(title,fmt(field),r.identity.currency);
    const q=r.symbol,day=r.day,canLab=["CN","HK","US","KR","TW","JP"].includes(r.identity.region);
    const notes=Object.entries(r.issues).map(([k,v])=>(pack.labels[k]||k)+" · "+v);
    const sources=Object.values(r.source);
    const missing=notes.length?alert(notes.join("。")):null;
    const openEvidence=r.evidence?fold("方法与纪要原段",stack(
      r.evidence.method.map(x=>row(h("a",{href:"/zettaranc-research/"+x.link,target:"_blank",rel:"noopener"},x.ref),bold(x.topic),x.claim,text(x.counter))),
      text(r.evidence.mentions.limitation),r.evidence.mentions.items.map(x=>text(x.ref+" · "+x.excerpt)))):null;
    const material=r.industry;
    return stack(panel((r.name||q)+" · "+q,stack(
      row(tag(r.demo?"虚构演练":r.strict?"整批严格截点":"按资料日回看",r.demo?"warn":"info"),plain("资料日 "+day),text("采集 "+r.collected)),
      div("lab-facts",fact((t.last||"待核")+" 收盘",t.close),card("市场环境",t.environment,r.benchmark+" · 20 日相对 "+fmt(t.relative)+" 个百分点"),
        card("量价阶段",t.stage,t.signal),card("价格回撤",pct(t.drawdown),"最近最多 252 根收盘")),
      r.historical?alert("本批次采集晚于资料日。历史收盘与报表期间只供回看，未使用后来取得的预期。"):null,
      missing,output(r,pack.document),
      fold(audit.ok?"数字与业务条件复算一致":"复算出现差异，请先核对",stack(
        text(Object.entries(audit.counts).map(([k,n])=>k+" "+n+" 项").join("，")),
        audit.errors.map(x=>alert(x)),audit.limits.map(x=>text(x))),!audit.ok),
      !r.demo?row(
        canLab&&r.rows?btn("带入一键研究",()=>Desk.companyStudy(q,pack),"primary"):null,
        material?btn("打开存储产业研究",()=>go("memory215",{q,day})):null,
        btn("连续模拟账户",()=>go("sim215",{q,day})),btn("查看历史验证",()=>go("universe215"))):null,
      text("批次 "+r.batch.slice(0,16)+" · 报告 "+r.fingerprint.slice(0,16)+" · "+r.rows+" 根标的日线 / "+r.market_rows+" 根基准日线"))),
      panel("证据与限制",stack(r.risks.map(x=>text("• "+x)),
        t.checks.length?fold("逐项检查建仓、洗盘、拉升和出货",table(["假设","条件","依据","反证与失效"],t.checks.map(x=>[x.label,test(x.passed),x.evidence,x.counter]))):null,
        t.conditions?fold("检查 B1、B2、B3",stack(Object.entries(t.conditions).map(([name,checks])=>
          row(bold(name),Object.entries(checks).map(([key,ok])=>row(text(key),test(ok))))),
          text("当前防线 "+fmt(t.line,3)+" · J "+fmt(t.j)+"。只根据历史量价检查规则，缺行业、宽度和资金等资料时不能据此定仓。"))):null,
        t.events.length?fold("同股历史信号与结果",stack(text("按可见日线从信号收盘到 20 根后收盘，未计交易成本和股息。"),
          table(["日期","信号","防线","观察至","毛变化"],t.events.slice().reverse().map(x=>[x.day,x.label,fmt(x.line),x.end||"未到期",pct(x.change)])))):null,
        openEvidence)),
      material?panel("存储产业 · "+material.status,stack(material.facts.map(x=>plain(x)),material.risks.map(x=>text(x)),
        fold("专题来源",stack(material.sources.map(x=>row(link(x.url,x.title),text(x.period||""))))))):null,
      r.asset==="ETF"?null:panel("财报与现金流",stack(
        text("报表期末按供应商显示，金额为百万原币。历史数据可能经重列，核查最早可用日期请看公告和原件。"),
        r.annual.length?accountTable(r.annual):text("暂无年报"),
        r.quarterly.length?fold("季度数据",accountTable(r.quarterly)):null,
        r.supplements.length?fold("当地来源的补充披露",table(["期间","口径","币种","可见日或更新日","收入","净利","资产","负债","基本 EPS"],
          r.supplements.map(x=>[x.period,x.kind,x.currency,x.published,money(x.sales),money(x.income),money(x.assets),money(x.liabilities),fmt(x.basic_eps)]))):null,
        r.checks.length?fold("来源差异",table(["指标","来源","期间","主表（百万）","复核（百万）","差异"],
          r.checks.map(x=>[x.metric,x.source,x.period,money(x.base),money(x.external),pct(x.change)])),true):null,
        r.sec_checks?.length?fold("SEC 年报后损益核对",table(["起始日","截止日","申报日","指标","单位","申报原值","单季核算","核对结果"],
          r.sec_checks.map(x=>{
            const f=r.facts[x.fact];
            const label={sales:"收入",income:"净利润",common:"普通股归属利润",operating:"营业利润",eps:"稀释每股盈利"};
            return [f.start||"待核",f.period,f.filed,label[x.metric],f.unit,fmt(f.value),fmt(x.base),
              x.reason||(x.metric==="eps"?"仅核对披露进度":"已核对")];
          })),r.sec_checks.some(x=>x.reason)):null,
        r.share_checks?.length?fold("公告股数对照",table(["期间","口径","披露日","行情商股数","公告股数","差异","版本","来源"],r.share_checks.map(x=>[
          x.period,x.kind==="ordinary_end"?"期末在外普通股":"稀释加权股数",x.published,fmt(x.base),fmt(x.value),pct(x.change),
          x.conflict?"冲突待核":x.latest?"最新":"旧版",link(x.url,x.provider)])),true):null,
        r.disclosure_versions?.length?fold("SEC 同期金额变更",table(["期间","指标","口径","首见日期","首见金额","最新日期","最新金额"],r.disclosure_versions.map(x=>[
          x.period,x.tag,x.unit,x.first,fmt(x.first_value),x.latest,x.ambiguous?"同日冲突":fmt(x.latest_value)])),true):null,
        r.facts.length?fold("SEC 版本记录 · 最近 80 条",table(["申报日","报告期","表格","指标","数值","单位","申报编号"],r.facts.slice(0,80).map(x=>[x.filed,x.period,x.form,x.tag,fmt(x.value),x.unit,x.accession]))):null)),
      r.asset==="ETF"?null:panel("分析师预期与修订",forecasts(r.estimates)),
      r.asset==="ETF"?null:panel("下一年度盈利与估值",stack(
        r.model.target?text("年报 "+r.model.period+" · 目标财年末 "+r.model.target+"（按上年末推算） · "+r.model.profit_basis):null,
        r.model.share_history?.length?fold("检查股数变化",stack(
          text("基期股数 "+fmt(r.model.share_anchor)+" 股，优先对比普通股期末数。单季变化超过 5% 须核对后再估值。"),
          table(["季末","期末股数","相对基期"],r.model.share_history.map(x=>[x.period,fmt(x.shares),pct(x.change)]))),!!r.model.blocked?.length):null,
        r.model.blocked?.map(msg=>alert(msg)),model(r))),
      panel("公告、公司行动与来源",stack(
        fold("公告或新闻 · "+r.alerts.length,stack(r.alerts.length?r.alerts.slice(0,50).map(x=>row(text(x.day),tag(x.kind),link(x.url,x.title))):text("暂无匹配项。"),text("仅预览最近 50 条，导出 JSON 可查完整批次。"))),
        fold("公司行动 · "+r.actions.length,stack(text("历史价格已按拆股调整。请勿重复计算拆并股。分红日期源自行情服务，请核实派付日。"),
          table(["日期","事项","数值","币种"],r.actions.slice().reverse().map(x=>[x.day,({dividends:"分红",splits:"拆并股",capitalGains:"资本利得"})[x.kind],fmt(x.value,5),x.currency])))),
        fold("来源与指纹",table(["来源","采集时间","响应 SHA-256"],sources.map(x=>[link(x.url,x.name),x.received,x.sha256]))))));
  }
  register("global215",async ctx=>{
    const demo=ctx.demo, out=stack(), library=div("stack"), status=div("stack"), archive=div("stack"), groups=div("stack");
    const q=input(demo?"SIM.US":ctx.params.q||"MU.US",{readOnly:demo,placeholder:"例如 2330.TW"}),day=input(ctx.params.day||"",{type:"date"});
    const strict=input("",{type:"checkbox"}), batch=select([["","最近批次"]],"");
    const fields={};
    const controls=grid(...[
      ["growth","待预测期间收入增速 %",5],["margin","预计净利率 %",""],["dilution","股数变化 %",0],["pe","市盈率",15],
      ["stress","收入增速上下浮动（百分点）",15],["margin_stress","净利率上下浮动（百分点）",3],
      ["discount","现金流折现率 %",10],["terminal","永续增长率 %",2]
    ].map(([k,title,v])=>field(title,fields[k]=input(v,{type:"number",step:"any",placeholder:"留空取年报净利率"}))));
    function params(){return Object.fromEntries(Object.entries(fields).map(([k,n])=>[k,n.value]));}
    const loadBatches=async code=>{
      if(demo)return;
      const list=(await api("global215.batches",{q:code})).items;
      batch.replaceChildren(h("option",{value:""},"最近批次"));
      list.forEach(x=>batch.append(h("option",{value:x.batch},x.collected.slice(0,19)+" UTC · "+x.rows+" 根 · "+x.batch.slice(0,7))));
    };
    const generate=async()=>{
      out.replaceChildren(text("正在核对报表版本、预期与量价…"));
      try{
        const result=await api("global215.package",{q:q.value,batch:batch.value,day:day.value,strict:strict.checked,parameters:params()});
        out.replaceChildren(view(JSON.parse(result.document),result));
      }catch(e){out.replaceChildren(alert(e.message));throw e;}
    };
    const read=async (code,key)=>{
      q.value=code;day.value="";await loadBatches(code);batch.value=key||"";
      await generate();out.scrollIntoView({block:"start"});
    };
    const catalog=async()=>{
      const items=(await api("global215.catalog")).items;
      library.replaceChildren(items.length?table(["证券","最近采集 UTC","日线","待核来源"],items.map(item=>item.error?[item.error,"—","—","—"]:
        [btn(item.symbol,()=>read(item.symbol,item.batch),"text"),item.collected.slice(0,19),item.count,item.problems])):
        text("尚无批次。选择上方代码，点击「获取公开资料」，完成后可断网复核。"));
    };
    const watch=input(ctx.params.q||"MU.US"), span=select([["1y","一年"],["2y","两年"],["5y","五年"],["10y","十年"]],"5y");
    const memory=input("",{type:"checkbox"}),sec=input("",{type:"checkbox"}),full=input("",{type:"checkbox",checked:true});
    const time=input("19:30",{type:"time"}),plan=div("stack");
    const config=()=>({symbols:watch.value,span:span.value,memory:memory.checked,sec_access:sec.checked,full:full.checked});
    const permission=(values)=>"证券 "+values.symbols+"。将向 Yahoo Finance 发送证券和基准代码，按市场查询东方财富、台交所、IRBANK 或 Naver。"+
      (values.sec_access?"SEC 直连会使用本机 SEC_USER_AGENT 中的联系方式。":"")+
      (values.memory?"另访问 GitHub 原件、SEC、Yahoo、IDC 和 Roundhill 更新存储资料。":"")+
      "请确认有权访问。资料仅保存在本机，不上传账户、交易或预算。";
    const showLog=async()=>{
      const logs=(await api("global215.logs")).items;
      archive.replaceChildren(...logs.map(x=>fold((x.slot?"定时":"手动")+" · "+x.started.slice(0,19)+" UTC · "+x.stage,
        table(["证券","本轮结果","需复核"],x.results.map(v=>[v.symbol,v.error||v.summary,v.warnings||"—"])))));
      if(!logs.length)archive.replaceChildren(text("暂无更新记录。"));
    };
    let pollTimer;
    const poll=async(auto=false)=>{
      clearTimeout(pollTimer);
      const reply=await api("global215.status"),task=reply.task;
      const planText=reply.plan?.enabled?"已授权每日 "+reply.plan.time+" 北京时间，覆盖 "+reply.plan.symbols.join("、"):(reply.plan?.warning||"当前未开启定时更新。");
      plan.replaceChildren(text(planText));
      status.replaceChildren(row(tag(task.stage,task.running?"info":"good"),task.running?btn("停止本轮",async()=>{
        await api("global215.stop");await poll();
      }):null),...task.results.map(x=>row(
        x.batch?btn("查看 "+x.symbol,()=>read(x.symbol,x.batch),"text"):bold(x.symbol),text(x.summary||x.error),x.warnings?text(x.warnings):null)));
      if(task.running){
        pollTimer=setTimeout(()=>{if(status.isConnected)poll(true).catch(()=>{});},1600);
      }else if(auto){
        await catalog();
        const first=task.results.find(x=>x.batch);
        if(first&&status.isConnected)await read(first.symbol,first.batch);
      }
    };
    const update=async()=>{
      const v=config();if(!await confirm("获取公开资料",permission(v),"开始获取"))return;
      await api("global215.update",{...v,confirmed:true});await poll(true);
    };
    const schedule=async enabled=>{
      const cfg=config();
      if(!await confirm(enabled?"确认定时更新":"关闭定时更新",enabled?permission(cfg)+" 工作台运行时，北京时间 "+time.value+" 之后每天最多启动一次。":"保留历史批次，取消以后的联网授权。"))return;
      await api("global215.configure",{...cfg,time:time.value,enabled,confirmed:true});await poll();
    };
    const sub=input("",{type:"file",accept:".json"}),company=input("",{type:"file",accept:".json"});
    const secImport=async()=>{
      if(!sub.files[0]||!batch.value)throw Error("请选择本地批次和 SEC 申报索引。");
      if(!await confirm("另存 SEC 批次","核对股票代码、CIK 和资料来源。原批次保留。"))return;
      const result=await api("global215.sec",{q:q.value,batch:batch.value,confirmed:true,
        submission:await sub.files[0].text(),company:company.files[0]?await company.files[0].text():""});
      await catalog();await read(q.value,result.batch);
    };
    q.onchange=async()=>{batch.replaceChildren(h("option",{value:""},"最近批次"));await loadBatches(q.value);};
    if(!demo){
      await catalog();await loadBatches(q.value);await poll();
      if(ctx.params.batch)batch.value=ctx.params.batch;
    }
    const collect=demo?panel("先读一份完整的公司研究",stack(
      text("下方的示例科技使用虚构数据。试着调低净利率，观察每股盈利、估值和预期差的变化。"),
      row(btn("切换到个人研究",()=>Desk.switchMode(false),"primary"),btn("存储行业示例",()=>go("memory215")),btn("全球历史验证",()=>go("universe215"))))):
      panel("获取公开资料",stack(text("快捷代码用于填写待更新列表。已有资料可展开下方「本机已保存的证券」，点代码重开报告。首次建议先取一只。"),
        row(["600519.SH","MU.US","0700.HK","2330.TW","8035.T","000660.KS","DRAM.US"].map(c=>btn(c,()=>{watch.value=c;},"quiet"))),
        grid(field("待更新的证券",watch),field("日线范围",span)),row(field("包含财报、公告和预期",full),btn("获取公开资料",update,"primary")),
        fold("联网范围和定时更新",stack(
          text("未授权时只读取已有批次。日线采用 Yahoo Finance 拆股调整价。报表和预期各自只有来源提供的有限期间。"),
          row(field("同步存储资料",memory),field("使用 SEC 官方接口",sec,"需设置 SEC_USER_AGENT")),
          grid(field("每天运行时间 · 北京",time),plan),
          row(btn("授权每日更新",()=>schedule(true)),btn("停用定时更新",()=>schedule(false)),btn("查看运行记录",showLog)),
          archive)),status,fold("本机已保存的证券",library)));
    const form=panel("复核本机批次",stack(grid(field("研究代码",q),field("资料日 · 当地",day,"留空取批次的当地采集日"),demo?null:field("已存版本",batch)),
      fold("调整盈利与估值假设",controls),
      demo?null:fold("补充 SEC 文件",stack(text("下载与美股代码对应的 EDGAR JSON，选择已存版本后另存。"),
          row(link("https://www.sec.gov/search-filings/edgar-application-programming-interfaces","SEC 下载说明")),
          grid(field("Submissions",sub),field("Companyfacts（可选）",company)),btn("核对并另存",secImport))),
      row(btn("生成公司研究",generate,"primary"),field("严格按整批采集日截断",strict))));
    if(demo||ctx.params.batch)await generate();
    return div("lab stack gp",collect,form,out);
  });
})();
