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
    return row(btn("导出 Markdown",()=>save("md",r.markdown)),btn("导出 JSON",async()=>save("json",key==="study"? (await api("records216.export",{fingerprint:r.fingerprint})).document:JSON.stringify(r,null,2))));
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
  function reviewed(g){
    if(!g?.original||!g?.report)return null;
    const a=g.original,b=g.report;
    const rows=[["资料日",a.day,b.day],["模式",a.strict?"严格":"回看",b.strict?"严格":"回看"],
      ["指纹",a.fingerprint.slice(0,14),b.fingerprint.slice(0,14)]];
    const names={margin:"净利率 %",pe:"市盈率",growth:"收入增速 %",dilution:"股数变化 %",stress:"收入压力 · 点",
      margin_stress:"净利率压力 · 点",discount:"折现率 %",terminal:"永续增长率 %"};
    for(const [k,v] of Object.entries(names)){
      const value=x=>x.model.assumptions?.[k]??(k==="margin"?"取适用年报":"—");
      rows.push([v,value(a),value(b)]);
    }
    const center=x=>x.model.scenarios?.find(v=>v.name==="基准");
    rows.push(["基准每股收益",fmt(center(a)?.eps),fmt(center(b)?.eps)],
      ["基准估值 · 报价币种",fmt(center(a)?.quote_value),fmt(center(b)?.quote_value)]);
    return stack(blank("两份报告资料日不同。原件只供对照，研究结论按收盘日判断，空白不从原件补值。"),
      table(["条件","原公司报告","收盘日版本"],rows));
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
    return stack(Desk.decision216(r),panel(r.symbol+"  ·  "+r.day,stack(
      row(tag(r.source,r.demo?"warn":"info"),b(fmt(r.price,3)+" "+r.currency),text(r.basis,"  ·  ",r.at)),
      div("lab-facts",card("长期配置",g.allocation,r.cycle.stage),card("量价形态",g.shape,"形态防线 "+fmt(g.line,3)),
        card("市场环境",g.environment,"行业相对 "+fmt(g.relative)+" 个百分点"),card("个人计划",g.budget,"浮动 "+pct(r.position.pnl_pct))),
      r.global_review?fold("同批公司研究与估值",stack(
        text("公司估值沿用同批假设，报告附有原件。价格、形态与预算按当前研究日核对。"),
        reviewed(r.global_review),h("pre",{class:"gp-report"},r.global_review.summary),
        r.global_review.original?fold("原资料日公司报告 · 不计入收盘日判断",h("pre",{class:"gp-report"},r.global_review.original.markdown)):null)):null,
      r.decision?text(r.decision.brief[3].answer):g.passed?div("note","可进入模拟观察，等待后续行情。"):blank("暂停新增模拟仓　"+g.reasons.join(" · ")),
      text(r.receipt||(r.recorded?"原始登记　"+r.recorded:r.registration)),text("数据批次 ",r.revision.slice(0,14),"　研究指纹 ",r.fingerprint.slice(0,14))),downloads("study",r)),
      panel("逐项核对 · 15 项",div("lab-sections",r.sections.map((x,i)=>fold(
        String(i+1).padStart(2,"0")+"　"+x.title,stack(div("",explain(x.fact)),extras[i],div("note caution",explain(x.counter)),
          ...(r.decision?.fields?.[i]?.first_visible?[((f)=>fold("时点、假设和失效条件",stack(
            text("资料日 "+f.day+" · 单位 "+f.unit),
            text("首次可见　"+f.first_visible),text("采集　"+f.collected),
            text("假设　"+f.assumption),text("失效　"+f.invalidation))))(r.decision.fields[i])]:[]),
          ...(x.facts||[]).map(value=>div("lab-source",value)),text(x.evidence_kind||"依据","　",x.source)),[1,2,4,10].includes(i))))),
      panel("数据出处与截点",stack(table(["证券","根数","起始日","末日"],Object.entries(r.checks).map(([k,v])=>[k,v.count,v.start||"—",v.end||"—"])),
        r.sources.length?fold("披露、修订和采集记录",listing(["类型","资料日","首次可用或修订","采集","来源"],r.sources,
          x=>[x.kind,x.date,x.known,x.collected||"—",x.source])):text("需区分资料日期和实际采集时间。"))),
      ...(r.disclosures?[panel("公司披露与基金敞口",stack(
        r.product_record?h("a",{href:r.product_record.url,target:"_blank",rel:"noopener noreferrer"},"美光 2026 财年 10-K · 产品收入、单价和位元出货 ↗"):null,
        r.disclosures.notes.map(n=>text(n)),
        r.disclosures.items.length?r.disclosures.items.map((v,i)=>div("lab-source",
          row(b(v.period),h("a",{href:v.url,target:"_blank",rel:"noopener noreferrer"},"核对原件 ↗")),
          div("",r.disclosures.summary[i]),text("公告 ",v.published||"未核"," · 采集 ",v.collected),
          fold("原始响应指纹",text(v.sha256)))):text("当前对象或时点缺发行人档案。请查原始批次。"),
        r.disclosures.summary.slice(r.disclosures.items.length).map(x=>div("",x)),
        fold("对象纪要与反证 · "+r.mentions.items.length+" 条",stack(text(r.mentions.limitation),
          r.mentions.items.map(v=>div("lab-source",noteRef(v),div("",v.excerpt)))))))]:[]),
      panel("方法出处与反证",r.references.length?stack(r.references.map(x=>div("lab-source",row(noteRef(x),b(x.topic)),div("",x.claim),text(x.counter)))):
        text("截点内缺可核对的纪要。"),btn("查阅完整体系",()=>go("lab",{tab:"method",day:r.day}))));
  }
  async function study(ctx){
    const demo=ctx.demo, out=stack(), controls={}, loaded=demo?[]:(await api("lab.sources")).pools;
    const source=select([["csv","本地 CSV"],...(loaded.length?[["pool","已有股票池"]]:[]),
      ["global215","全球数据已存批次"],["quality","质量中心已存批次"],["live","联网日线"],["kr_public","韩股公开日线"]],ctx.params.batch||ctx.params.prospect_id?"global215":loaded.length?"pool":"csv");
    const saved=select(loaded.map((x,i)=>[i,x.name+" · "+x.symbol]),0);
    const q=input(ctx.params.q||"",{placeholder:"如 000660.KS 或 SK 海力士"}), day=date(demo?"2026-06-12":ctx.params.day||"");
    const stock=file(),index=file(),industry=file(),strict=tick(),record=tick(),publicCheck=tick();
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
    const stress=fields([["base_sales","年度收入"],["base_cost","年度变动成本"],["period_expense","期间费用"],
      ["tax_rate","税率 %"],["share_count","总股本"],["price_change","均价变化 %"],["bits_change","出货变化 %"],
      ["unit_cost_change","单位成本变化 %"],["share_change","股数变化 %"],["pe_change","估值倍数变化 %"]]);
    const independent=fields([["global_return","全球参照 20 日变化 %"],["pe","情景估值倍数"]]);
    const words=grid([["advantage","竞争优势"],["contrary","反面证据"],["evidence_source","依据与日期"],["earnings_basis","量价与盈利背离的解释及出处"]].map(
      ([k,l])=>field(l,controls[k]=input("",{maxLength:300}))));
    const mandate=select([["dynamic","动态观察"],["integrated","综合研究"]],"dynamic");
    const leader=select([["","未核实"],["yes","有领先依据"],["no","未领先"]],"");
    const plans=demo?[]:(await api("prospect216.state")).items.filter(x=>x.rule==="POLICY"&&x.compatible&&!x.stopped);
    const planned=select([["","独立研究"],...plans.map(x=>[x.id,x.market+" · "+x.start+" · "+x.count+" 只 · "+x.id.slice(0,12)])],ctx.params.prospect_id||"");
    if(!demo&&ctx.params.prospect_id&&!planned.value)throw Error("未找到可用的综合研究计划，请回到连续前瞻观察选择。");
    planned.onchange=()=>{refresh()};
    const evidenceDay=date("");
    const at=input("",{type:"datetime-local"});
    function pick(){const v=loaded[+saved.value];if(v){q.value=v.symbol;day.value=v.day}}
    saved.onchange=pick;
    function refresh(){
      const mode=demo?"demo":source.value,pool=mode==="pool",batch=mode==="quality"||demo;
      if(pool)pick();
      const observing=mode==="global215"&&!!planned.value;
      mandate.disabled=record.disabled=observing;
      if(observing){mandate.value="integrated";record.checked=false;}
      box.replaceChildren(grid(demo?field("教学证券",input("900091.SH",{readOnly:true})):field("来源",source),
        demo?null:pool?field("已导入的股票池",saved):field("证券代码或名称",q),
        field("资料日 · 当地",day,demo?"内置模拟批次":observing?"请填写处于登记窗口内的计划交易日":"空白取文件末日或最近可用日"),
        field("研究产品",product)),
        ...(demo||pool||mode==="global215"?[]:[grid(field("市场基准",bench),field("行业参照",sector),batch?null:field("类型",asset))]));
      if(mode==="csv")box.append(grid(field("标的 CSV",stock),field("基准 CSV",index),field("行业 CSV",industry),field("价格口径",basis)),
        text("日线表头 date,open,high,low,close,volume。只给标的也能研究形态。上传基准或行业 CSV 时，请同时填写对应的证券代码。若有 symbol、ticker 或证券代码列，逐行核对。仅有六列时，请先确认文件身份。"),
        fold("第一次导入 · 下载虚构日线",stack(text("分别下载文件并选入上面的三栏。代码按文件名填，日期留空，口径选原始价。勿与真实行情混用。"),
          row(["AAA.US","MKT.US","IND.US"].map((s,i)=>h("a",{href:"/examples/research/"+s+".csv",download:s+".csv"},["标的","基准","行业"][i]+" "+s))))));
      if(mode==="global215"){
        if(plans.length)box.append(field("前瞻计划（可选）",planned,"选择后仅按该计划年表复核，证券和日期须在登记窗口内。全条件齐备的第一份快照一经保存，后续版本不能替换。"));
        box.append(text("使用全球数据页的"+(ctx.params.batch?"指定":"最新")+"批次，标的和基准自动读取。未填行业参照时保留缺项。"),field(observing?"行业参照 CSV（用于时机对照）":"行业参照 CSV（可选）",industry),field("行业 ETF 代码",sector));
        if(ctx.params.review){
          const ref=JSON.parse(sessionStorage.getItem("company-"+ctx.params.review)||"null");
          if(!ref||ref.fingerprint!==ctx.params.review)box.append(text("本标签页中没有原报告参数。请从公司研究页重新带入。"));
          else box.append(text("公司附件 · "+ref.day+" · "+(ref.strict?"严格截点":"回看")+" · "+ref.fingerprint.slice(0,16)+
            "。净利率 "+(ref.parameters.margin!=null&&ref.parameters.margin!==""?ref.parameters.margin+"%":"沿用年报")+"，市盈率 "+(ref.parameters.pe||15)+" 倍。"+
            "已锁定公司估值。若要更改，请先返回公司研究重新生成。"));
        }else box.append(text("仅选批次将按公司模型默认参数回看。如需沿用自定义假设，请从公司研究页带入。"));
      }
      if(mode==="live")box.append(blank("沪深使用腾讯前复权，港美使用 Yahoo。韩股另选专用入口。"));
      if(mode==="kr_public")box.append(text("仅向 Yahoo 请求已核交易年表内的韩国日线。如标的 000660.KS、基准 069500.KS。"));
      if(!demo&&mode!=="global215")box.append(field("联网复核发行人资料",publicCheck,"可选。海力士、美光、苹果核对本版已收录公告，DRAM.US 匹配当期基金文件。严格采集模式禁用。"));
      if(batch)box.append(row(field("严格采集",strict),text("按当时可见且已采集的版本研究。")));
      const fixed=mode==="global215";
      for(const k of ["eps","forecast","cash","margin","pe"]){controls[k].disabled=fixed}
      params.replaceChildren(field("模拟用途",mandate,"动态观察沿用量价与风险门槛。综合研究另要求行业、龙头、现金流和估值通过，前瞻同条件观察须保存该用途快照。"),
        fold("行业、盈利和估值假设",stack(grid(field("是否行业龙头",leader),field("依据日期",evidenceDay)),fixed?text("公司估值使用同批模型。要调整净利率或倍数，请先在公司研究中修改。"):null,batch?text("经营数据来自资料批次。可补充情景和竞争依据。"):ops,
          independent,words)),fold("量价、成本与估值联动",stack(text("仅用于公司年度假设。收入、成本、费用与股数采用同一数量级，倍数填在上栏。变化为零也须填写 0。未填写时不计算。"),stress)),fold("持仓成本与风险预算",stack(text("同币种同口径，无持仓或其他占用时请输入 0。"),portfolio)),
          fold("调整资料截止时刻",field("北京时间",at)));
      out.replaceChildren();
    }
    if(!demo&&ctx.params.review&&ctx.params.batch){
      const ref=JSON.parse(sessionStorage.getItem("company-"+ctx.params.review)||"null");
      planned.onchange=()=>{
        if(ref&&ref.batch===ctx.params.batch)day.value=planned.value?ref.day:ctx.params.day;
        refresh();
      };
    }
    source.onchange=refresh;refresh();
    async function calculate(){
      const mode=demo?"demo":source.value;
      const body={day:day.value,product:product.value,mode,mandate:mandate.value,leader:leader.value,evidence_day:evidenceDay.value,...collect(controls)};
      if(at.value)body.at=at.value+"+08:00";
      if(!demo)Object.assign(body,{q:q.value,benchmark:bench.value,sector:sector.value,asset:asset.value});
      if(mode==="csv")Object.assign(body,{stock_csv:await read(stock),market_csv:await read(index),sector_csv:await read(industry),basis:basis.value});
      if(mode==="global215"){
        for(const k of ["eps","forecast","cash","margin","pe"])delete body[k];
        if(planned.value)body.prospect_id=planned.value;
        if(ctx.params.batch)body.batch=ctx.params.batch;
        if(ctx.params.review){
          const ref=JSON.parse(sessionStorage.getItem("company-"+ctx.params.review)||"null");
          if(!ref||ref.fingerprint!==ctx.params.review||ref.batch!==body.batch||(body.prospect_id?ref.day:ctx.params.day)!==body.day)
            throw Error("公司报告参数或收盘日已变化。请从公司研究页重新带入。");
          if(ref.strict||ref.day!==body.day){
            if(!await confirm("确认按收盘日回看","一键研究按 "+body.day+" 收盘回看，不能作为严格时点判断。公司附件保留原报告 "+ref.day+" 的参数与指纹。若日期不同，将另外计算收盘日版本，晚到资料不计入当日判断。","保留原件并回看"))return;
            body.confirm_review=true;
          }
          body.origin_review=ref;
        }
        body.sector_csv=await read(industry);
      }
      if(mode==="pool")body.pool=loaded[+saved.value].id;
      if(mode==="quality"||demo)body.strict=strict.checked;
      if(mode==="live"||mode==="kr_public"){
        if(!await confirm("联网查询行情","向相应行情源发送标的、基准及行业参照代码与日期。请确认使用权限。","查询"))return;
        body.online=true;
      }
      if(!demo&&mode!=="global215"&&publicCheck.checked){
        if(!await confirm("联网核实发行人资料","访问标的对应的公司或基金官网。仅请求公开页面，不传持仓或资金。登记时会再次核对。","核实"))return;
        body.check_public=true;
      }
      if(!box.isConnected&&!demo)return;
      status.textContent="正在核对资料…";out.replaceChildren();
      try{
        const r=await api("lab.study",body);
        out.replaceChildren(studyView(r));
        if(!record.checked){edit.open=false;if(edit.isConnected)edit.scrollIntoView({block:"start"})}
        status.textContent="完成 · "+r.day;
        if(!demo&&record.checked){
          if(r.read_only||r.decision?.can_record===false){status.textContent=r.permission?.block||"仅供研究 · 当前暂不登记单笔模拟";return}
          if(r.price==null){status.textContent="无行情，仅预览";return}
          if(!await confirm("核对个人计划和标准模拟",r.registration+" 同入口同股同日保留首份。确认后在本机封存报告与模拟计划。","确认登记"))return;
          const saved=await api("lab.study",{...body,plan_id:r.plan_id,record:true,confirmed:true});
          out.replaceChildren(studyView(saved));edit.open=false;edit.scrollIntoView({block:"start"});status.textContent="登记完成 · "+saved.day;
        }
      }
      catch(e){status.textContent="核对未完成";throw e}
    }
    const form=panel("输入研究对象",stack(box,params,div("row between",row(btn("生成研究报告",calculate,"primary"),status),
      demo?tag("教学数据 · 不写个人账本","warn"):field("同时登记模拟判断",record))));
    const edit=fold("选择证券、资料与研究假设",form,!demo);
    edit.classList.add("edit216");
    if(demo)await calculate();
    return stack(row(btn("全球数据与公司研究",()=>go("global215")),btn("研究快照",()=>go("records216")),btn("存储与 ETF",()=>go("memory215")),btn("产业专题",()=>go("sectors216"))),edit,out);
  }
  async function method(ctx){
    const term=input(ctx.params.term||"曼城",{maxLength:80}),day=date(ctx.params.day||""),strict=tick(),out=stack();
    async function search(){
      const r=await api("lab.method",{term:term.value,day:day.value,strict:strict.checked});
      const parts=(xs,content)=>xs.length?xs.map(content):text("当前范围没有记录。");
      out.replaceChildren(panel("按资料日查证",stack(div("",r.summary),r.warnings.map(text=>div("note",text))),downloads("method",r)),
        panel("历史观察池",stack(text(r.pool.summary),r.pool.warnings.map(x=>text(x)),
          r.pool.rows.map(x=>fold(x.name+" · "+x.state,stack(text(x.mention),
            x.events.map(v=>div("lab-source",row(noteRef(v),b(v.state)),div("",v.claim),text(v.excerpt),blank(v.counter)))))))),
        panel("决策与调整依据",stack(parts(r.decisions,x=>fold(x.topic+" · "+x.ref,stack(
          row(tag(x.layer),noteRef(x)),b(x.claim),div("",x.trigger),blank(x.counter),text(x.excerpt)))))),
        panel("战法条件与失效",stack(parts(r.tactics,x=>fold(x.name,stack(row(tag(x.layer),text(x.scope)),
          div("",x.condition),blank(x.failure),text(x.refs.join(" / "))))))),
        panel("观点变化",stack(parts(r.changes,x=>div("lab-source",row(noteRef(x),b(x.topic)),div("",x.claim),text(x.trigger),text(x.counter))))),
        panel("逐字命中的纪要",stack(parts(r.mentions,x=>div("lab-source",noteRef(x),div("",x.excerpt))))));
    }
    await search();
    return stack(panel("查投资体系与原始记录",stack(grid(field("关键词",term),field("截至资料日",day),field("严格资料日",strict)),
      row(btn("检索",search,"primary"),["完整体系","曼城","B1","B2","B3","失败","重提","暂缓","淘汰"].map(k=>btn(k,()=>{term.value=k==="完整体系"?"":k;return search()}))))),out);
  }
  async function history(ctx){
    const out=stack(),bars=file(),pool=file(),source=input(""),basis=input(""),start=date(),split=date(),end=date(),flags=tick();
    const fee=input("5",{type:"number"}),slip=input("5",{type:"number"}),tax=input("0",{type:"number"}),hold=input("20",{type:"number"});
    const names=["基准持有","行业龙头","单纯低 J","完整 B1","市场环境","行业强度","破位退出","动态仓位","质量估值"];
    function diagnostics(s){
      const d=s.diagnostics,p=d.paired;
      const line=(name,r)=>[name,r?.trades??"—",pct(r?.net_pct??null),pct(r?.matched_pct??null),pct(r?.cash_pct??null),pct(r?.drawdown_pct??null)];
      return stack(text("在风险定仓 H 和质量估值 I 之间，先只要求两项资料齐全。"),
        table(["分组","成交","净收益","同仓基准","持现","回撤"],[line("H",s.groups.H),line("仅资料齐全",d.coverage),line("I",s.groups.I)]),
        text("C 和 D 共同可算 "+p.eligible+" 个窗口，至少一组无订单排除 "+p.excluded_no_pair+" 个，未结排除 "+p.excluded_unknown+" 个，成交受阻排除 "+p.excluded_blocked+" 个，对照缺失排除 "+p.excluded_unmatched+" 个。"),
        blank("事后选择的共同窗口只用于敏感性检查，不能替代完整样本。"),
        table(["共同窗口","成交","净收益","同仓基准","持现","回撤"],[line("低 J",p.C),line("完整 B1",p.D)]),
        d.failures.length?table(["组别","未结原因","笔数"],d.failures.map(x=>[x.group,x.reason,x.count])):text("没有未结交易。"));
    }
    const view=(s,label)=>fold(label+"　"+s.first+" — "+s.last,stack(
      text("候选 "+s.candidates+" 次 · B1 "+s.b1+" 次 · 到期 "+s.mature_b1+" 次 · 统一成本"),
      table(["组别","成交","净收益","相对基准","回撤","持现","费用","未结"],Object.entries(s.groups).map(([key,x],i)=>
        [key+" "+names[i],x.trades,pct(x.net_pct),pct(x.excess_pct),pct(x.drawdown_pct),pct(x.cash_pct),pct(x.costs_pct),x.unknown])),
      fold("逐项贡献 · 后组减前组",table(["组别","净变化（百分点）","回撤差","持现差","成交数差"],Object.entries(s.contributions).map(([k,v])=>
        [k,fmt(v.net_pct),fmt(v.drawdown_pct),fmt(v.cash_pct),v.trades]))),
      fold("资料覆盖与可比窗口",diagnostics(s)),
      fold("未入选原因与后续方向",stack(text("仅明确过滤计入错过或避跌。按可重叠的证券日统计，旧口径包含缺项。"),
        table(["组","分类","上涨","下跌","持平","端点未知"],Object.entries(s.groups).slice(1).flatMap(([k,x])=>
          [["明确过滤",x.filtered],["资料不足",x.missing],["旧口径",x.legacy]].map(([t,z])=>[k,t,z.up,z.down,z.flat,z.unknown]))))),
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
    const out=stack(),original=stack(), feedback=div("sub");
    const lots=file();
    async function importLots(){
      const csv=await read(lots);
      if(!csv)throw Error("请选择已核实日期的港交所交易单位 CSV。");
      if(!await confirm("确认更新港股每手股数","我已核对代码、每手股数、有效期间、可知日和出处。替换本机交易单位表，保留已封存判断。","确认替换"))return;
      const saved=await api("lab.lots",{csv,confirmed:true});
      feedback.textContent="已保存 "+saved.count+" 条。资料指纹 "+saved.sha256.slice(0,14);
    }
    async function show(){
      const r=await api("lab.paper"), a=r.automatic;
      const switcher=a?panel("收盘后自动登记",stack(row(tag(a.enabled?"已开启":"已关闭",a.enabled?"good":""),
        btn(a.enabled?"停用登记":"启用登记",async()=>{
          if(await confirm("调整个人收盘登记",a.note,"确认")){
            await api("lab.automatic",{enabled:!a.enabled,confirmed:true});await show();
          }
        }),btn("查看收盘计划",()=>go("automation"))),text(a.note),
        fold("港股交易单位 · 本机证据表",stack(
          text("仅在资料有效且判断日已可知时取用。没有对应手数时保留观察。"),
          text("表头 symbol,lot,since,until,known_on,source"),
          field("港交所交易单位 CSV",lots),row(btn("下载港交所当日 CSV",async()=>{
            if(!await confirm("下载港交所证券名单","仅访问 www.hkex.com.hk 的公开名单。核对日期和交易单位后，再选择下载的文件导入。","下载"))return;
            const info=await api("lab.hkex",{confirmed:true});
            const url=URL.createObjectURL(new Blob([info.csv],{type:"text/csv;charset=utf-8"}));
            h("a",{href:url,download:"HKEX-"+info.day+".csv"}).click();
            setTimeout(()=>URL.revokeObjectURL(url),2000);
            feedback.textContent=info.day+" · "+info.count+" 条，略过 "+info.skipped+" 条，仅当日有效。原表 SHA-256 "+info.sha256;
          }), btn("导入已核单位表",importLots),
          h("a",{href:"/docs/paper.md",target:"_blank"},"准备资料")),feedback)))):null;
      const personal=r.rows.filter(x=>x.personal);
      out.replaceChildren(...[switcher,r.operations.length?panel("收盘任务日志",stack(
          text("无日志日未知，任务成功不代表登记成功。"),
          listing(["任务","首日","末日","成功","错过","失败","阻断","待核","休市","错过日期"],r.operations,
            x=>[x.job,x.first,x.last,x.success,x.missed,x.failed,x.blocked,x.pending,x.rest,x.missed_dates.join("、")||"—"]))):null,panel("模拟判断 · "+r.count+" 条",stack(text(ctx.demo?"仅演示流程，不写入个人数据":"按登记时刻区分前瞻和补录。各入口的模拟资金分开，不合并统计。"),
        r.basis_warning?text(r.basis_warning):null,
        r.books.map(x=>stack(row(b(x.market+" · "+x.mode+" · "+x.channel+" · V"+x.rule_version),tag(x.currency)),
          div("lab-facts",card("标准模拟权益",fmt(x.equity),"初始资金 "+fmt(x.capital)),
          card("模拟净收益",pct(x.net_pct),"费用 "+fmt(x.fees)),card("回撤",pct(x.drawdown_pct),"现金 "+fmt(x.cash)),
          card("已退出",x.completed+" / "+x.count,"同窗超额 "+fmt(x.matched_excess_pct)+" 个百分点")),
          x.blocked_shock!=null?text("截至 ",x.as_of,"，受阻或触线市值 ",fmt(x.blocked),"。按防线与 ",x.blocked_shock,
            "% 压力取较大损失，风险占用 ",fmt(x.risk),"，剩余 ",fmt(x.risk_left),x.risk_left<0?"，暂停新增。":"。"):
            text("旧版模拟沿用原始规则，受阻仓可能低估风险，不作为新增额度。"),
          text(x.first," 至 ",x.last," 登记 ",x.registered_days," 天，期间无登记交易日 ",x.missing_days??"待核",
            " 天。观察到期 ",x.due," 条，其中待补 ",x.unresolved," 条。年表不足 ",x.unverified_calendar," 条。"),
          text("前瞻已到期且退出 ",x.forward_samples," 条，其中假定成交 ",x.forward_assumed," 条，盈利 ",x.forward_gains," 条，可配对 ",x.forward_paired," 条，其中跑赢 ",x.forward_outperformed," 条。"),
          x.gap.length?blank("暂停核算 · "+x.gap.join("、")):null)),
        listing(["日期","证券","类别","入口","信号","原因","防线","每手","计划股数","状态","复核","净收益","超额（百分点）"],r.rows,
          x=>[x.date,x.has_research?btn(x.symbol,async()=>{
            const study=await api("lab.saved",{fingerprint:x.source});
            original.replaceChildren(studyView(study));original.scrollIntoView({block:"start"});
          },"text"):x.symbol,x.mode,x.channel,x.signal||"—",x.reason,fmt(x.stop),x.lot??"待核",x.planned,
          x.status,x.review,pct(x.net_pct),fmt(x.excess_pct)],
          "尚未登记。回到一键研究生成第一份个人报告，勾选同时登记模拟判断。")),downloads("paper",r)),
        personal.length?panel("个人新增额度与标准模拟",stack(
        text("个人栏单独复核每笔假设新增仓位，不合计为组合收益。股数上界包括已持有数量。"),
        listing(["日期","证券","个人净值","总股数上界","原持股","个人新增","标准计划","个人成交","个人状态","单笔净损益","净值影响","复核"],personal,
          x=>[x.date,x.symbol,fmt(x.personal.nav),x.personal.cap??"待核",fmt(x.personal.shares),
            x.personal.planned,x.planned,x.personal.filled,x.personal.status,fmt(x.personal.pnl),
            pct(x.personal.nav_change_pct),x.personal.block||x.personal.review]))):null,
        r.comparisons.length?panel("同股同日的两种筛选",stack(text("只对相同口径、同类、同版本且均已退出的标准模拟计算差值。"),
          listing(["日期","证券","主动筛选","自动筛选","主动状态","自动状态","主动减自动（百分点）"],r.comparisons,
            x=>[x.date,x.symbol,x.manual_passed?"通过":"未通过",x.auto_passed?"通过":"未通过",
              x.manual_status,x.auto_status,fmt(x.manual_minus_auto_pct)]))):null].filter(Boolean));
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
