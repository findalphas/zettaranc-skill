(() => {
  "use strict";
  const {register,api,h,input,field,select,table,btn,go,stack,row,panel,div,plain,fmt,pct,tag,confirm,empty}=Desk;
  const text=(...parts)=>div("sub",...parts), caution=s=>div("note caution",s);
  const fold=(title,body,open=false)=>h("details",{class:"lab-fold",open},h("summary",null,title),body);
  const grid=(...parts)=>div("gp-grid",...parts),metric=(label,value)=>div("lab-fact",text(label),h("b",null,value));
  const short=v=>v?v.slice(0,12):"未取得";
  const pass=x=>x==null?"缺项":x?"通过":"未过";
  const percent=v=>v==null?"—":pct(100*v);
  const explain={on_time:"按时",late:"补录",waiting:"待登记",missed:"漏登",calendar:"缺下一交易日年表"};
  const ruleName=rule=>rule==="POLICY"?"研究报告同条件":rule==="J13"?"低 J 对照":rule;
  const stat={stable:"无明显变化",watch:"观察",alert:"衰减预警",insufficient:"证据不足"};
  const describe=x=>Object.entries(x).map(([k,v])=>k+" "+v).join(" · ")||"暂无记录";
  function save(data){
    const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
    h("a",{href:url,download:"prospect-"+data.id.slice(0,12)+".json"}).click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const file=()=>input("",{type:"file",accept:".csv"});
  async function csv(n){
    const f=n.files[0];if(!f)return "";
    if(f.size>1000000)throw Error("年度日历应小于 1 MB。");
    return f.text();
  }
  register("prospect216",async ctx=>{
    const demo=ctx.demo, root=stack(),list=stack(), body=stack();
    const call=(verb,arg={})=>api("prospect216."+verb,arg);
    let selected=ctx.params.id, sequence=0;
    async function load(id=selected,month,day){
      const turn=++sequence;
      selected=id;
      const r=await call("report",{id,month,day});
      if(turn!==sequence||selected!==id)return;
      const p=r.plan, m=r.monthly, entries=r.days.filter(v=>v.date.slice(0,7)===r.month);
      const selectedDay=entries.find(x=>x.date===r.day);
      async function action(verb,message,values={}){
        if(!await confirm("确认本机操作",message,"确认继续"))return;
        await call(verb,{id:r.id,head:r.head,confirmed:true,...values});
        await refresh(r.id,r.month,r.day);
      }
      const summary=panel(p.market+" · "+ruleName(p.rule)+" · "+p.symbols.length+" 只",stack(
        row(tag(demo?"虚构演练":r.stopped?"已停止":r.scheduled?"已授权自动登记":"手动登记","info"),text("观察 "+r.first+" 至 "+r.last+" · "+p.benchmark)),
        text(p.symbols.join("、")+"。"+(p.guard?"过滤防守日。":"不做防守过滤。")+"标的双边总成本 "+p.cost_bps+" 基点。"),
        div("lab-facts",metric("已到达交易日",r.available+" / "+p.days),metric("按时登记",r.days.filter(d=>d.timing==="on_time").length),
          metric("已计价窗口（含重叠）",r.settled),metric("到期缺行情",r.unsettled)),
        r.need_calendar?caution("当前日历只覆盖至 "+r.calendar_end+"，未知交易日留空。请在计划管理补充后续完整年度日历。"):null,
        r.warning?caution(r.warning):null,r.legacy?caution("旧方法计划只保留原判与旧窗口手动计价，可追加缺失年度日历。旧自动登记已失效，新增观察请另建计划。"):
          !r.compatible?caution("原规则或日历指纹不匹配。仅查看历史，请新建实验。"):null,
        p.policy?text("研究条件版本 "+short(p.policy)+"。取该日首份条件齐全的综合研究快照，锁定原批次。入选不代表仓位许可。"):null,
        text("登记时间 "+p.created+" · 规则 "+short(p.method)+" · 记录链 "+short(r.head)),
        row(btn("刷新状态",()=>load(id,r.month,r.day)),btn("导出全部观察 JSON",async()=>save(await call("export",{id,month:r.month,day:r.day}))),
          !demo&&(r.compatible||r.legacy)?btn("追踪到期结果",()=>action("follow","读取本机同批标的与基准日线，封存首次可核算窗口，不补写入选判断。")):null)));
      const controls=[];
      if(!demo){
        const extension=file();
        if(r.compatible&&!r.stopped)controls.push(
          text("自动登记只查本机。须先在全球数据页取数或另行授权定时更新。任一标的、同批基准或必要判断缺失时等待。仅在决定保留缺项时手动封存。"),
          row(btn(r.scheduled?"停用自动登记":"启用自动登记",()=>action("configure",r.scheduled?"仅停用本计划的本机自动登记，保留历史。":
              "工作台打开时，收盘后至下一次开盘前，本机资料齐备即为 "+p.symbols.join("、")+" 保存全名单判断，并核对到期结果。此授权不联网。",{enabled:!r.scheduled})),
              btn("停止新增观察",()=>action("stop","本计划将停止接收新观察，自动登记同步关闭。可继续手动追踪旧窗口和复核原记录。"))));
        if(r.need_calendar&&(r.compatible||r.legacy))controls.push(
          field("追加年度日历 CSV",extension,"与模拟账户同格式，须全年逐日、注明公开来源。只接受空缺年份。"),
          btn("核对并追加年表",async()=>action("extend","只为原计划补充未知日期，保留原日历与信号。",{calendar:await csv(extension)})));
      }
      const months=select(r.months,r.month),days=select(entries.slice().reverse().map(d=>[d.date,d.date+" · "+explain[d.timing]]),r.day);
      months.onchange=()=>load(id,months.value);
      days.onchange=()=>load(id,r.month,days.value);
      const entered=selectedDay&&["on_time","late"].includes(selectedDay.timing);
      const drill=entry=>{
        const proof=entry.evidence,comment=entry.comment;
        const reason=select(r.comment_types,comment?.cause||"无法判断");
        const note=h("textarea",{rows:2,maxLength:500,value:comment?.note||""});
        const facts=proof.sources||{};
        return fold(entry.symbol+" · "+entry.decision+" · 五种期限和资料",stack(
          text(entry.reason+"。登记口径 "+explain[entry.timing]+"。"+(entry.environment||"")+" "+(entry.stage||"")),
          text("行情批次 "+short(proof.batch)+" · 财务 "+short(proof.financial)+" · 预期 "+short(proof.expectations)+" · 产业 "+short(proof.industry)),
          proof.snapshot?text("综合快照 "+short(proof.snapshot)+" · 保存 "+proof.saved+" · 选股 "+pass(proof.selection)+" · 时机 "+pass(proof.timing)):null,
          proof.calendar?text("计划补充日历 "+short(proof.calendar)):null,
          proof.replay?caution("使用晚到批次回看。只复原量价，不引入晚到的财务、产业或预期。"):null,
          proof.period?text("最近年度或单季 "+proof.period+" · "+(proof.sector||"无产业覆盖")):null,
          proof.revisions?.map(x=>text(x.provider+" · "+x.target+" · EPS 30 天变动 "+fmt(x.delta)+" "+x.currency)),
          Object.keys(facts).length?fold("资料采集与来源摘要",table(["资料","采集时刻","SHA-256 前 12 位"],
            Object.entries(facts).map(([k,v])=>[k,v.received,short(v.sha256)]))):null,
          proof.risks?.map(textValue=>text("• "+textValue)),
          table(["期限","开盘日","到期日","统计状态","标的净变化","基准","相对","最差盘中变化"],entry.windows.map(w=>[
            w.horizon,w.entry_day||"—",w.exit_day||"—",w.reason,percent(w.net),percent(w.benchmark),percent(w.excess),percent(w.mae)])),
          !demo&&entered?stack(grid(field("个人判断的偏差来源",reason),field("补充说明",note,"可选，最多 500 字。仅保存到本机。")),
            btn("追加复核",()=>action("comment","追加本次复核，保留原判断和历次说明。",{symbol:entry.symbol,day:r.day,cause:reason.value,note:note.value}))):null));
      };
      const daily=selectedDay?panel("每天看完整名单",stack(
        grid(field("信号月份",months),field("观察日期",days)),
        row(tag(explain[selectedDay.timing]),text(r.recorded?"实际登记 "+r.recorded:"尚未登记")),
        !demo&&r.deadline?text("截止 "+r.deadline+"（UTC）。"+(r.scheduled?"全名单资料齐备后自动封存。":"请在截止前登记。")+
          (p.policy?"逐只保存当日同批快照并核对条件。":"请核对每只股票与同批基准的当日收盘及连续日线。")+
          "未登记就到截止时刻将记为漏登。"):null,
        !demo&&r.deadline&&p.policy?row(p.symbols.map(q=>btn("研究 "+q,()=>go("lab",{q,day:r.day,prospect_id:id}),"quiet"))):null,
        !demo&&!entered&&r.compatible&&!r.stopped&&selectedDay.timing!=="calendar"?btn(selectedDay.timing==="waiting"?"登记当日完整名单":"补录这一天",
          ()=>action("capture",selectedDay.timing==="waiting"?"封存 "+r.day+" 全部候选。缺少完整量价、基准或所需快照也会立即封为缺项，以后无法覆盖。资料可能稍后到齐时，请取消并等待。":"已错过登记时刻，按补录保存。不会纳入前瞻表现。",{day:r.day}),"primary"):null,
        table(["代码","判断","原因","市场","收盘","防线","收盘减触发防线"],r.current.map(x=>[x.symbol,x.decision,x.reason,x.environment||"—",fmt(x.close),fmt(x.line),fmt(x.line_distance)])),
        r.current.map(drill))):panel("等第一天收盘",text("首个可观察交易日 "+r.first+"。请在当天行情可用后、下次开盘前完成登记。"));
      const monthReport=panel("月度复核 · "+(r.month||"待观察"),stack(
        text("按信号月统计。"+describe(m.coverage)+"。观察数量以证券与交易日配对计数。"),
        ["B1","B2","B3"].includes(p.rule)&&r.compatible?text("按时登记的形态中，收盘触及或跌破防线 "+m.touches+" 次。保留形态观察，不允许据此新增。"):null,
        table(["持有交易日","入选可比数","平均净变化","净超额","跑赢次数","拒绝可比数","拒绝组净超额"],
          m.windows.map(x=>[x.days,x.selected.observed,percent(x.selected.net),percent(x.selected.excess),x.selected.wins,
                           x.rejected.observed,percent(x.rejected.excess)])),
        text("20 日复核 · "+describe(m.reasons)),text("个人复核 · "+describe(m.causes)),
        fold("哪些窗口未纳入",stack(m.windows.map(x=>text(x.days+" 日 · "+describe(x.excluded))))),
        p.policy?text("综合研究先核对报告原日的标的与基准收盘，再取到期后最早同批且全窗有价的资料。缺口不计为零。"):null,
        text("标的次日开盘至到期收盘的变化，减费用，再和同期基准毛变化比较。含重叠的原始数字只供逐笔核对。未确认真实成交，不代表账户回报。")));
      const decay=panel("规则表现有没有走弱",stack(
        text("按预先固定的前后两段比较，跨段与重叠窗口不计。样本、独立时间块或覆盖不足时不预警。"),
        r.stats.length?table(["持有日","前段净超额","近期净超额","变化","结论","原因"],r.stats.map(g=>[
          g.horizon,percent(g.reference.excess),percent(g.recent.excess),percent(g.change),stat[g.state],g.reason])):text("暂无按时登记且可判定的记录。")));
      body.replaceChildren(summary,daily,monthReport,decay,...(controls.length?[panel("计划管理",stack(controls))]:[]));
    }
    const symbols=h("textarea",{rows:2,placeholder:"例如 MU.US, DRAM.US"}),start=input("",{type:"date"}),calendar=file();
    const rule=select(["B1","B2","B3",["J13","低 J 对照（J 小于 13）"],["POLICY","研究报告同条件（需保存当日快照）"]],"B1");
    const days=input(120,{type:"number",min:1,max:500}),cost=input(20,{type:"number",min:0,max:1000});
    const guard=input("",{type:"checkbox",checked:true});
    const guidance=div("sub");
    rule.onchange=()=>{
      const policy=rule.value==="POLICY";
      guard.disabled=policy;
      if(policy)guard.checked=true;
      guidance.textContent=policy?"只放可核对企业盈利的公司，须保留市场过滤。先到全球数据页采集当日收盘资料，再从计划内逐只进入综合研究，保存当日同批的完整快照。全名单资料齐备后再登记。":
        "B1、B2、B3 只认当日新触发。低 J 为独立对照。财务、产业与预期仅附证据，不参与上述四种量价规则。";
    };
    rule.onchange();
    async function create(){
      const payload={symbols:symbols.value,start:start.value,rule:rule.value,guard:guard.checked,days:Number(days.value),
                     cost_bps:Number(cost.value),calendar:await csv(calendar)};
      if(!await confirm("冻结独立实验",symbols.value+" · "+ruleName(rule.value)+" · "+days.value+" 个交易日。名单、费用和规则将固定。起始日最早为下次开盘，缺年表时仅显示可查日。","确认冻结"))return;
      const answer=await call("create",{...payload,confirmed:true});
      await refresh(answer.id);body.scrollIntoView({block:"start"});
    }
    const newPlan=()=>fold("冻结新的研究名单",stack(
      text("同一计划只放一个市场。点示例可填写代码。每次新建独立保存，不改旧计划和 2027 年实验。"),
      row(["MU.US DRAM.US","000660.KS 005930.KS","603986.SH 002049.SZ","0700.HK 0981.HK","2330.TW 2408.TW","8035.T 6723.T"].map(
        s=>btn(s,()=>{symbols.value=s;},"quiet"))),
      field("候选代码（最多 50 只）",symbols),
      grid(field("观察规则",rule),field("起点 · 当地",start,"留空从下次开盘开始"),field("观察交易日数",days),
           field("标的双边成本（基点）",cost),field("市场防守时拒绝",guard)),
      guidance,
      field("年度日历 CSV（缺年表时可补）",calendar),
      btn("确认名单与规则",create,"primary")),!selected);
    async function refresh(id,month,day){
      if(demo)return load("demo",month,day);
      const reply=await call("state"), rows=reply.items.filter(x=>!x.error);
      selected=rows.find(x=>x.id===id)?.id||rows[0]?.id;
      const choices=select(rows.map(x=>[x.id,x.market+" · "+ruleName(x.rule)+" · "+x.start+" · "+x.count+" 只 · "+x.id.slice(0,8)+(x.stopped?" · 已停止":"")]),selected);
      choices.onchange=()=>load(choices.value);
      list.replaceChildren(...reply.items.filter(x=>x.error).map(x=>caution(x.error)),newPlan(),
        ...(rows.length?[field("已冻结的实验",choices)]:[]));
      if(selected)await load(selected,month,day);
      else body.replaceChildren(empty("从事前名单开始","先选同一市场的两三只证券。冻结以后，到全球数据页取数，再回来登记。",
        btn("打开全球数据",()=>go("global215"))));
    }
    root.append(panel("连续前瞻观察",stack(demo?caution("以下是虚构练习。J 值、缺项与补录为预设事件，不代表历史收益。试选 2025 年 5 月看漏登与补录。"):
      text("先冻结名单，再按当地收盘日登记。按时与补录分开保存，事后再看落选对象。本页不访问外网。"),
      row(btn("打开全球数据",()=>go("global215")),demo?btn("切换到个人研究",()=>Desk.switchMode(false),"primary"):null))),
      list,body);
    await refresh(selected);
    return div("lab stack gp",root);
  });
})();
