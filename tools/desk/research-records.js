(() => {
  "use strict";
  const {api,h,btn,select,field,table,panel,tag,confirm,go,toast,row,div,stack,plain,register}=Desk;
  const text=(...s)=>div("sub",...s);
  const label=r=>[r.symbol,r.day,r.mode,r.version,r.id.slice(0,9)].join(" · ");
  const detail=(name,...body)=>h("details",{class:"lab-fold"},h("summary",null,name),stack(body));
  const words={margin:"净利率",pe:"市盈率",growth:"收入增速",dilution:"股数变化",stress:"收入压力",
    margin_stress:"净利率压力",discount:"折现率",terminal:"永续增长率",advantage:"竞争优势",earnings_basis:"量价与盈利背离的解释及出处",contrary:"反面证据",
    passed:"通过",line:"防线",reasons:"限制原因",allocation:"长期配置",signal:"信号",shape:"形态",
    environment:"市场环境",budget:"预算",stop:"个人防线",shares:"持股数",cost:"均价",product:"研究产品",
    leader:"行业龙头",evidence_day:"依据日期",mandate:"模拟用途",prospect_id:"前瞻计划",nav:"净值",cap_pct:"集中度上限",risk_pct:"风险预算",price:"价格",overlap:"间接市值",used_risk:"其他已占风险"};
  const translate=k=>k.split(" · ").map(v=>Object.hasOwn(words,v)?words[v]:v).join(" · ");
  function save(name,raw){
    const u=URL.createObjectURL(new Blob([raw],{type:"application/json;charset=utf-8"}));
    h("a",{href:u,download:"research-"+name.slice(0,16)+".json"}).click();
    setTimeout(()=>URL.revokeObjectURL(u),2000);
  }
  Desk.decision216=function(r,archived=false){
    if(!r.decision)return null;
    const p=r.policy;
    const status=x=>x==null?"缺项":x?"通过":"未过";
    const d=r.decision, themes=r.themes||[], args={q:r.symbol,day:r.day,strict:r.strict?"1":"0"};
    const actions=row(!r.demo&&!archived?btn("保存研究快照",async()=>{
      if(!await confirm("在本机保存原报告","将保留可能含个人持仓、成本和研究假设的完整报告。仅保存在 local，保存快照不会登记模拟。","保存快照"))return;
      const saved=await api("records216.save",{confirmed:true,fingerprint:r.fingerprint});
      toast("已保存 · "+saved.id.slice(0,12));
    },"primary"):null,!archived&&!r.demo?btn("重开与对比",()=>go("records216")):null,
    r.receipt||r.recorded?btn("核对模拟登记",()=>go("lab",{tab:"paper"})):null,
    btn(r.receipt||r.recorded?"按原判断核对连续账户":"连续模拟账户",()=>go("sim215",r.receipt||r.recorded?{study:r.fingerprint}:{})),btn("跟踪全体候选",()=>go("prospect216")));
    return panel(r.symbol+"　"+r.day+" 的研究结论",stack(
      div("q216",d.brief.map(({title,answer})=>div("answer216",h("b",null,title),div("",answer)))),
      p?stack(div("note"+(p.triggered===true?"":" caution"),(p.mode==="integrated"?"综合研究":"动态观察")+"用途 · 综合研究"+p.decision+" · "+p.reason),
        detail("哪些条件决定入选 · "+p.version,table(["环节","条件","判定","要求"],p.checks.map(x=>[x.section,x.label,status(x.passed),x.rule])),
          text(p.note),text("规则指纹 "+p.method),
          p.mode==="integrated"?text("观察前先冻结名单。当天从全球批次生成并保存本用途快照，系统复核同批次首份记录。"):text("综合判定独立列示。切换综合研究用途后，未通过或缺项均暂停新增。"))):null,
      d.events?.length?detail("重大事件与待核事项 · "+d.events.length,d.events.map(x=>div("note caution",x))):text("未取得可核实的事件，不代表没有风险。"),
      themes.map(v=>detail(v.topic+" · "+v.fingerprint.slice(0,12),
        (v.facts||[]).map(x=>div("lab-source",x)),(v.risks||[]).map(x=>div("note caution",x)),
        text("以下入口会按所选日期重新读取本机资料。原依据保留在这份快照中。"),
        row(btn("重查专题",()=>go(v.topic==="存储产业"?"memory215":"sectors216",
          {...args,product:r.assumptions?.product||""}))))),
      actions),tag((archived?"已封存 · ":"")+d.state,d.executable?"good":"warn"));
  };
  register("records216",async ctx=>{
    const intro=panel("保存当时的理由，回来核对变化",stack(
      text("在一键研究生成报告后选择「保存研究快照」。这里显示封存时的正文，断网也可重开。重新研究会产生独立的报告。"),
      row(btn("研究一只股票",()=>go("lab"),"primary"),btn("原模拟账本",()=>go("lab",{tab:"paper"})),
        btn("独立试用",()=>go("blind216")))));
    if(ctx.demo)return stack(intro,div("note","演练不会读取个人文件。切换至个人模式后可在本机保存和比较报告。"));
    const review=stack();
    const inspect=async()=>{
      const data=await api("records216.review");
      const summary=Object.entries(data.counts).map(([k,v])=>k+" "+v).join(" · ");
      review.replaceChildren(text(summary||"未找到可统计的研究资料。"),
        text("待核提示 "+data.items.length+" 条，读取异常 "+data.errors+" 处。"+data.note));
      if(data.items.length)review.append(table(["类别","代码","日期","编号前缀","核对事项"],
        data.items.map(x=>[x.area,x.symbol||"—",x.day||"—",x.ref||"—",x.reason])));
    };
    intro.append(detail("升级后复查旧记录",text("只读检查本机快照、公司批次、前瞻计划和模拟账本。不会联网或改动原件。"),
      btn("只读排查旧记录",inspect),review));
    const {items,damaged}=await api("records216.list"),out=stack();
    const warning=damaged.length?div("note caution",damaged.length+" 份快照未通过校验。请从备份恢复。"+damaged.join("、")):null;
    if(!items.length)return stack(intro,warning,div("note","还没有可用的个人快照。"));
    const symbols=select([...new Set(items.map(r=>r.symbol))],null,{"aria-label":"证券"}),slot=stack();
    function draw(){
      const rows=items.filter(r=>r.symbol===symbols.value),opts=rows.map(r=>[r.id,label(r)]);
      const old=select(opts,opts[1]?.[0]),now=select(opts,opts[0][0]);
      async function open(id){
        const data=await api("records216.open",{id}),r=data.report;
        out.replaceChildren(...[Desk.decision216(r,true),
          panel("原报告 · "+r.version,stack(text("研究指纹 "+r.fingerprint),
            h("pre",{class:"gp-report immutable216"},r.markdown)),btn("导出完整 JSON",()=>save(id,data.document)))].filter(Boolean));
      }
      async function diff(){
        if(old.value===now.value)throw Error("请选择两份不同的记录。");
        const d=await api("records216.diff",{before:old.value,after:now.value});
        const show=v=>h("pre",{class:"delta216"},v==null?"—":typeof v==="boolean"?(v?"是":"否"):typeof v==="string"?v:JSON.stringify(v,null,2));
        out.replaceChildren(panel("两次研究的变化 · "+d.changes.length+" 项",stack(
          text(label(d.before)+" → "+label(d.after)),d.comparable?null:div("note caution","币种、基准、截点或价格口径有变化，价格和收益不能直接比较。"),
          table(["项目","原快照","对比快照"],d.changes.map(x=>[translate(x.field),show(x.before),show(x.after)])),
          text("仅对照研究字段。收益需另用同口径行情和实际持有区间检验。"))));
      }
      const windowDays=select([5,10,20,60,120].map(n=>[String(n),n+" 个交易日"]),"20",{"aria-label":"观察期"});
      const fee=Desk.input("20",{type:"number",min:"0",max:"1000",step:"1"});
      const csv=()=>h("input",{type:"file",accept:".csv"}),stock=csv(),market=csv();
      const read=async el=>el.files[0]?await el.files[0].text():"";
      let requestId=0;
      const invalidate=()=>{requestId++; out.replaceChildren()};
      for(const el of [stock,market,now,windowDays,fee])el.addEventListener("input",invalidate);
      async function history(){
        invalidate();
        const run=requestId;
        const ref=rows.find(x=>x.id===now.value), id=now.value;
        if(fee.value==="")throw Error("请填写双边总成本。");
        let request={id,horizon:+windowDays.value,cost_bps:+fee.value};
        if(stock.files.length||market.files.length){
          const {report:r}=await api("records216.open",{id});
          if(!stock.files.length||!market.files.length)throw Error("请同时提供标的和基准 CSV。");
          if(!await confirm("核实后续行情","第一份为 "+ref.symbol+"，第二份为 "+r.benchmark+"，价格口径均为 "+r.basis+"。文件须含原研究日。只有六列时无法自动确认身份，请核对来源。结果仅在本机计算。","口径一致"))return;
          Object.assign(request,{symbol:r.symbol,benchmark:r.benchmark,basis:r.basis,stock_csv:await read(stock),market_csv:await read(market)});
        }
        const data=await api("records216.history",request);
        const pct=x=>x==null?"—":(100*x).toFixed(2)+"%";
        const yn=x=>x==null?"缺项":x?"通过":"未过";
        if(now.value!==id||run!==requestId||!now.isConnected)return;
        out.replaceChildren(panel("同条件历史复判 · "+data.symbol+" 对 "+data.benchmark,stack(
          text(data.note),text(data.source+" · "+data.basis+" · "+data.horizon+" 日 · 双边成本 "+data.cost_bps+" 基点"),
          data.rows.length?table(["结论","日期数","计价","排重后","平均净超额"],data.summary.map(x=>[x.decision,x.total,x.priced,x.independent_windows,pct(x.mean_excess)])):
            div("note caution",data.damaged||Object.keys(data.excluded).some(key=>/首份|封存原件/.test(key))
              ?"首份判断或原件待核。请展开「升级后复查旧记录」，核对回执、原件和年表，保留旧档。"
              :"没有可复判的综合研究原件。请在一键研究选择综合研究，生成并保存。"),
          text("未纳入 · "+(Object.entries(data.excluded).map(([k,v])=>k+" "+v).join("，")||"无")+"。异常文件 "+data.damaged+"。"),
          data.rows.length?table(["原件","选股","时机","结论与理由","后续窗口","净超额"],data.rows.map(x=>[
            btn(x.day,()=>open(x.snapshot),"text"),yn(x.selection),yn(x.timing),stack(x.decision+" · "+x.reason,
              x.duplicates?text("另有 "+x.duplicates+" 份同日记录"):null),x.status+(x.frozen?" · 原封存":"")+(x.overlap?" · 重叠":"")+(x.exit_day?" · "+x.exit_day:""),pct(x.excess)])):null,
          row(btn("导出复判 JSON",()=>save(data.method,JSON.stringify(data,null,2))),text("仅用于历史对照，不计入事前记录。")))));
      }
      out.replaceChildren();
      slot.replaceChildren(row(field("证券",symbols),field("原快照",old),field("对比快照",now)),
        row(btn("重开原快照",()=>open(old.value)),btn("重开对比快照",()=>open(now.value)),
          rows.length>1?btn("逐项比较",diff,"primary"):text("再保存一份同股报告即可对比。")),
        detail("用综合研究条件核对后续",text("按对比快照选择证券与口径。默认查本机全球行情，也可指定同口径日线，须包含研究日和完整后续窗口。"),
          row(field("观察期",windowDays),field("双边总成本 · 基点",fee)),
          row(field("标的 CSV（可选）",stock),field("基准 CSV（可选）",market)),
          btn("按原条件复判",history,"primary")));
    }
    draw();symbols.onchange=draw;
    return div("lab stack",intro,warning,panel("本机快照 · "+items.length+" 份",slot),out);
  });
})();
