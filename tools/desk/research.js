(() => {
  "use strict";
  const {register, api, h, btn, field, select, input, table, panel, empty, tag,
         toast, confirm, fmt, go} = window.Desk;
  const div = (className,...children) => h("div",{className},...children);
  const row = (...items) => div("row",...items);
  const stack = (...items) => div("stack",...items);
  const grid = (...items) => div("grid3",...items);
  const note = text => div("note",text);
  const sub = text => div("sub",text);
  const title = text => h("strong",null,text);
  const expand = (label,...body) => h("details",{className:"rs-detail"},h("summary",null,label),stack(...body));
  const wrap = (...items) => div("research stack",...items);
  const textBox = (placeholder,rows=4) => h("textarea",{placeholder,rows,spellcheck:"false"});
  const amount = (x,d=2) => x==null ? "—" : fmt(Number(x),d);
  const percent = x => x==null ? "—" : amount(x)+"%";
  const metric = (label,value) => div("grow",sub(label),div("metric num",value));
  const ledgerNames = {deposit:"入金",withdraw:"出金",buy:"买入",sell:"卖出",dividend:"分红"};
  const books = {core:"底仓",trade:"动态仓"};
  const versionLabel = x => x.day+" · "+x.id.slice(0,8)+" "+x.id.slice(9,15).match(/../g).join(":")+" · "+x.id.slice(-4);
  const poolOptions = options => options.pools.map(p=>["pool/"+p.id,
    p.name+" · 已备 "+p.ready+"/"+p.count+(p.latest?" · "+p.latest:"")]);
  const sourceSpec = (value,ctx) => value.startsWith("pool/") ?
    {source:"pool",pool:value.slice(5)} : {source:value,archive:ctx.archive};
  function download(name,text) {
    const url = URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
    const link = h("a",{download:name,href:url});
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1500);
  }

  function accountView(report) {
    const audit = report.reconciliation;
    const state = {matched:["对账一致","good"],mismatch:["有差异 · 暂停判断","bad"],unchecked:["仅内部核算","warn"]};
    const blocks = [row(title(report.as_of+"  日末分账"),tag(...state[audit.status]),
      sub(report.journal.length+" 笔流水　"+report.lots.length+" 个批次"))];
    if (audit.status==="mismatch") blocks.push(panel("先检查对账差异",[
      note("请核对漏记的交易、金额与日期。以下数字仅供查错，核对一致后再做判断。"),
      table(["项目","币种 / 代码","账内","对账单","差额"],audit.differences.map(r=>[
        r.item==="cash"?"现金":"股数",r.key,amount(r.ledger),amount(r.statement),amount(r.difference)]))
    ]));
    for (const [currency,s] of Object.entries(report.currencies)) {
      const lots=report.lots.filter(l=>l.currency===currency);
      const totals=table(["分账","剩余成本","市值","已实现","未实现","净分红","总损益","至线风险","跳空 5%"],
        [["底仓",s.books.core],["动态仓",s.books.trade],["合计",s]].map(([label,b])=>[
          title(label),...["cost","value","realized","unrealized","income","pnl","risk","stress"].map(k=>amount(b[k]))]));
      const details = [
        grid(metric("账户权益",amount(s.nav)),metric("可用现金",amount(s.cash)),
          metric("至线风险 / 预算",amount(s.risk)+" / "+amount(s.limits?.budget))),
        totals,
        s.alerts.length ? note(s.alerts.join("。")) : sub("当前配置的集中度与预算未见超限。")
      ];
      if(lots.length) {
        details.push(title("逐笔成本与原预案"),
          table(["批次","证券","仓别","买入日","余量","单位成本","收盘","防线","预算","总损益"],lots.map(l=>[
            l.id,l.symbol,books[l.book],l.entry,l.shares,amount(l.unit_cost,4),amount(l.close,4),amount(l.stop,4),
            amount(l.budget),amount(l.pnl)])));
        for(const l of lots) {
          const context=report.quotes[l.symbol];
          const remarks=[l.chain,l.days?"观察 "+l.days+" 日":"",l.closed?"清仓 "+l.closed:"",
            context?.environment?"市场"+context.environment:"",context?.stage,context?.counter].filter(Boolean);
          details.push(div("rs-alert",row(title(l.id+" · "+l.symbol),tag(books[l.book]),
            l.hit?tag("已触线 "+l.hit,"bad"):tag(!l.shares?"已结清":l.complete?"行情完整":"待核",l.complete?"info":"warn")),
            sub(remarks.join(" · ")),l.alerts.length?div("sub",l.alerts.join("。")):sub("本期未记录异常。")));
        }
      }
      details.push(expand("集中度与限额",table(["类别","名称","持仓市值","占权益","上限"],s.weights.map(w=>[
        w.kind,w.kind==="仓别"?books[w.name]:w.name,amount(w.value),percent(w.pct),percent(w.limit)]))));
      blocks.push(panel(currency+" 账户",stack(...details),tag(lots.filter(l=>l.shares).length+" 个未平批次","info")));
    }
    blocks.push(expand("查看逐笔流水 · "+report.journal.length+" 笔",
      table(["日期","事件","编号","币种","现金变化","余额","关联批次","余量"],report.journal.map(j=>[
        j.date,ledgerNames[j.type],j.id,j.currency,amount(j.delta),amount(j.balance),j.lot||"—",j.remaining??"—"])),
      sub("流水指纹 "+report.events_sha256)));
    blocks.push(sub("各币种独立核对。缺少收盘或价格口径不一致时，不用上次价格补齐。风险与压力值均为原预案测算。"));
    return stack(...blocks);
  }

  function filePicker(label,target) {
    const picker=input("",{type:"file",accept:".csv,.json,.tsv,.txt"});
    picker.addEventListener("change",async()=>{
      const file=picker.files[0];
      if(!file) return;
      try{
        if(file.size>5*1024*1024) throw new Error("单份文件请控制在 5 MiB 以内");
        const value=new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer());
        target.value=value;
        target.dispatchEvent(new Event("input",{bubbles:true}));
      }catch(err){
        toast(err instanceof TypeError?"请将文件另存为 UTF-8 格式":err.message,"bad");
      }finally{picker.value="";}
    });
    return field(label,picker);
  }

  function addEntry(target,day) {
    const kinds=select(Object.entries(ledgerNames),"deposit");
    const currency=select(["USD","CNY","HKD","KRW"].map(s=>[s,s]),"USD");
    const controls={date:input(day,{type:"date"}),type:kinds,currency,
      book:select(Object.entries(books),"core"),basis:select([["raw","原价"],["split","拆股调整"]],"raw")};
    const labels={date:"日期",type:"类型",currency:"币种",id:"唯一编号",amount:"金额",symbol:"证券代码",
      book:"仓别",basis:"价格口径",shares:"股数",price:"成交价",fee:"成交总费用",lot:"原买入编号",
      stop:"预设防线",days:"观察日",exit_fee:"每股退出费",budget:"批次预算",chain:"产业链"};
    const optional=["stop","days","exit_fee","budget","chain"];
    const area=grid();
    let keys=[];
    const draw=()=>{
      const more={deposit:["amount"],withdraw:["amount"],dividend:["lot","amount"],sell:["lot","shares","price","fee"],
        buy:["symbol","book","basis","shares","price","fee",...optional.filter(k=>k!=="days"||controls.book.value==="trade")]};
      keys=["date","type","id","currency",...more[kinds.value]];
      area.replaceChildren(...keys.map(k=>{
        if(!controls[k]) controls[k]=input("",{placeholder:({symbol:"代码.市场",id:"例如 A001",fee:"无费用填 0"})[k]||""});
        return field(labels[k]+(optional.includes(k)?"（可选）":""),controls[k]);
      }));
    };
    kinds.onchange=controls.book.onchange=draw;
    draw();
    return expand("手动逐笔录入",area, row(btn("追加到流水草稿",()=>{
      const item={};
      for(const key of keys) {
        const value=controls[key].value.trim();
        if(!value && !optional.includes(key)) return toast("请填写"+labels[key],"warn");
        if(!value) continue;
        if(["shares","days"].includes(key)&&!/^[0-9]{1,11}$/.test(value)) return toast("股数和观察日须为整数","warn");
        item[key]=["shares","days"].includes(key)?Number(value):value;
      }
      let obj;
      try{
        obj=target.value.trim()?JSON.parse(target.value):{events:[]};
        if(!Array.isArray(obj.events)) throw new Error();
      }catch{ return toast("手动追加适用于空白或 JSON 流水。CSV 请直接编辑表格后重新导入。","warn"); }
      if(obj.events.some(e=>e.id===item.id))return toast("此编号已存在，请换一个","warn");
      obj.events.push(item);
      target.value=JSON.stringify(obj,null,2);
      target.dispatchEvent(new Event("input",{bubbles:true}));
      controls.id.value="";
      toast("已追加 "+item.id+"，共 "+obj.events.length+" 笔。预览通过后可保存。");
    },"quiet"),sub("先录入入金，再按实际成交顺序逐笔追加。")));
  }

  register("portfolio",async ctx=>{
    const options=await api("research.options",{});
    if(ctx.demo){
      const day=input(ctx.day&&ctx.day>="2026-05-21"&&ctx.day<="2026-06-12"?ctx.day:"2026-06-12",
        {type:"date",min:"2026-05-21",max:"2026-06-12"});
      const view=stack();
      async function render(){
        const res=await api("research.account",{day:day.value});
        view.replaceChildren(accountView(res.report));
      }
      await render();
      return wrap(panel("模拟流水",row(field("复盘日期",day),btn("重新核算",render,"primary"),
        sub("演示账按交易顺序回放，仅 6 月 12 日有独立对账单。切换到个人模式可导入本机流水。"))),view);
    }
    const day=input(ctx.day||new Date().toLocaleDateString("sv-SE",{timeZone:"Asia/Shanghai"}),{type:"date"});
    const ledger=textBox("支持中文表头 CSV、粘贴表格，或使用原有 ledger.json。请移除姓名、账户和令牌。",6);
    const statement=textBox('{"date":"2026-06-12","cash":{"USD":"3000"},"shares":{"AAA.US":100}}');
    const limits=textBox('{"USD":{"budget":"300","symbol_pct":"25","chain_pct":"40","trade_pct":"15"}}',3);
    const sources=[["none","仅核算流水与成本"],...poolOptions(options)];
    if(ctx.report?.rows?.length) sources.push(["archive","当前日报 · "+ctx.day]);
    const source=select(sources,"none");
    const versions=select([["","选择已保存版本"],...options.accounts.map(a=>[a.id,versionLabel(a)])],"");
    const view=stack();
    const results=stack();
    let revision=0;
    const invalidate=()=>{
      revision++;
      if(results.childNodes.length)results.replaceChildren(note("输入已修改，请重新预览。"));
    };
    const payload=()=>({day:day.value,ledger:ledger.value,statement:statement.value,limits:limits.value,
      ...sourceSpec(source.value,ctx)});
    const preview=async()=>{
      const current=revision;
      const result=await api("research.account",payload());
      if(revision!==current)return;
      const save=btn("保存本地版本",async()=>{
        if(!await confirm("保存本地分账","这将把全部导入流水、对账单和本次报告保存到 local/workbench/research。文件未加密，旧版本保留。","确认保存"))return;
        if(revision!==current)return toast("请重新预览","warn");
        const saved=await api("research.account",{...payload(),save:result.receipt});
        const item={id:saved.id,day:saved.report.as_of};
        versions.add(new Option(versionLabel(item),item.id),1);
        versions.value=item.id;
        toast("分账已保存，可在同日个人日报中选用");
        if(revision===current)results.replaceChildren(tag("已保存 · "+versionLabel(item),"good"),accountView(saved.report));
      },"primary");
      results.replaceChildren(row(save,sub("预览尚未保存，数据仅在本机处理。")),accountView(result.report));
      results.scrollIntoView({block:"start"});
    };
    const load=async()=>{
      if(!versions.value)return toast("请选择已保存版本","warn");
      if((ledger.value.trim()||statement.value.trim()||limits.value.trim()) &&
          !await confirm("载入分账","将替换页面内的流水、限额与对账单草稿。已存版本保留。","载入"))return;
      const res=await api("research.load",{id:versions.value});
      revision++;
      day.value=res.report.as_of; ledger.value=res.ledger; statement.value=res.statement;
      limits.value="";source.value="none";
      results.replaceChildren(note("显示保存时的结果。重算前请重新选择行情来源。"),accountView(res.report));
    };
    const tools=row(field("已存版本",versions),btn("载入分账",load,"quiet"));
    const form=stack(
      div("grid2",field("核算截止日",day),field("估值来源",source,"按批次匹配证券、币种及价格口径。")),
      addEntry(ledger,day.value),
      row(filePicker("导入 UTF-8 流水",ledger),btn("下载 CSV 模板",()=>download("ledger.csv","\ufeff"+options.columns.join(",")+"\r\n"),"quiet")),
      field("流水内容",ledger,"类型可填入金、出金、买入、卖出或分红。仓别填底仓或动态仓，价格口径填原价或拆股调整。"),
      expand("可选 · 预算与对账单",field("按币种覆盖限额 JSON",limits,"不填时沿用流水中的 limits。金额、比例用十进制字符串。"),
        filePicker("导入对账单 JSON",statement),field("独立对账单",statement,"对账单须与截止日一致，不填仅核对账内关系。")),
      row(btn("预览分账",preview,"primary"),sub("本机处理，不向行情源发送持仓。")));
    for(const el of [day,ledger,statement,limits,source])el.addEventListener("input",invalidate);
    if(ctx.report?.portfolio?.scope==="private")view.append(panel("当前日报",expand("查看封存的持仓核算",accountView(ctx.report.portfolio))));
    view.append(panel("个人分账",form,tools),results);
    return wrap(view);
  });

  const statusLabels={filled:"完成",purged:"窗口跨界",overlap:"重叠",no_calendar:"无基准",path_missing:"持有期缺口",
    buy_halt:"买入日停牌",buy_limit_up:"开盘涨停",buy_missing:"买入价缺失",buy_unknown:"买入状态未知",
    sell_halt:"卖出日停牌",sell_limit_down:"开盘跌停",sell_missing:"卖出价缺失",sell_unknown:"卖出状态未知",
    sell_delisted:"退市截尾",buy_delisted:"买入前退市"};
  const methodLabels={signal:"信号防线",white:"白线",yellow:"黄线",key:"关键 K",fixed:"固定跌幅",wait_B2:"等待 B2"};
  const variants={base:"基线",J8:"J < 8",J18:"J < 18",V10:"量增 10%",V20:"量增 20%",
    D25:"双 25",D30:"双 30",D35:"双 35"};
  const splits={trend:"市场趋势",liquidity:"市场量能",environment:"市场环境"};
  function studyView(run,signal="B1",axis="trend") {
    const {stats,plan}=run;
    const group=select(stats.controls.map(c=>[c.group,c.group]),stats.controls[0].group,{"aria-label":"市场分组"});
    const target=select(["B1","SB1","超级B1","B2","B3"].map(s=>[s,s]),signal,{"aria-label":"买点类型"});
    const section=select(Object.entries(splits),axis,{"aria-label":"对照维度"});
    const results=stack();
    const render=()=>{
      const active=r=>r.group===group.value;
      const same=r=>active(r)&&r.signal===target.value;
      const main=stats.primary.filter(active);
      const item=main.find(same);
      const blank=stats.controls.find(active);
      const failures=run.examples.filter(same);
      const watch=run.items.filter(r=>r.meta.group===group.value);
      const cover=stats.coverage.filter(active);
      const report=table(["信号","触发","成交","证券","胜率","净收益","超额 (点)","最差回撤","证据等级"],[
        ...main.map(x=>[x.signal===item.signal?tag(x.signal,"info"):x.signal,x.events,x.n,x.ids,percent(x.win),
          percent(x.net),amount(x.excess),percent(x.worst_dd),tag(x.label,x.label==="证据不足"?"warn":"info")]),
        ["无触发",blank.events,blank.n,blank.ids,percent(blank.win),percent(blank.net),amount(blank.excess),
          percent(blank.worst_dd),"仅供描述"]]);
      const rows=[
        row(title("样本外主检验"),tag(target.value,"info"),sub(plan.test_start+" 至 "+plan.end+" · "+watch.length+" 只证券")),
        report,
        note(target.value+"　"+item.reason+"。有效月份 "+item.months+"，正超额月 "+item.positive+
          "，校正后 p 值 "+amount(item.adjusted,4)+"。按原计划同时检验 "+stats.family+" 个假设。"),
        sub("信号后次开进入，持有 "+plan.horizon+" 个交易日后按开盘退出，延卖另计，标的与基准均扣成本。净收益、胜率和回撤均按实际完成样本计算。无触发组来自独立时点。"+
          "已假设可成交 "+item.assumed+" 笔。未知、重叠与截尾样本保留状态，不计为零收益。"),
        title("年度留出与环境对照"),
        div("grid2",
          table(["年度","此前成交","此前净收益","当年成交","当年超额 (点)"],
            stats.rolling.filter(same).map(v=>[v.year,v.train_n,percent(v.train_net),v.n,amount(v.excess)])),
          table([splits[section.value],"触发","成交","净收益","超额 (点)"],
            stats.splits.filter(x=>same(x)&&x.axis===section.value).map(v=>[
              v.value,v.events,v.n,percent(v.net),amount(v.excess)]))),
        title("失败与未成交路径"),
        sub("按状态各列最多 5 条，优先显示净收益最低的路径。样例不能代替全体样本统计。"),
        failures.length?table(["证券编号","信号日","结果","进场日","退出日","净收益","超额 (点)","回撤","环境"],failures.map(r=>[
          r.id,r.date,tag(statusLabels[r.status]||r.status,r.net<0?"bad":r.status==="filled"?"info":"warn"),
          r.entry||"—",r.exit||"—",percent(r.net),amount(r.excess),percent(r.drawdown),r.environment
        ])):empty("这组没有触发样本","更换信号或检查数据日期和预热期。"),
        expand("参数与防线对照",
          sub("参数仅作探索。防线差值为配对样本的替代方案净收益减固定持有净收益。"),
          div("grid2",table(["参数","成交","胜率","净收益","超额 (点)"],stats.sensitivity.filter(same).map(x=>[
            variants[x.variant]||x.variant,x.n,percent(x.win),percent(x.net),amount(x.excess)])),
          table(["防线","配对数","固定持有","替代方案","差值 (点)"],stats.comparisons.filter(same).map(x=>[
            methodLabels[x.method],x.n,percent(x.hold),percent(x.alternative),amount(x.delta)])))),
        expand("证据边界与输入覆盖",
          sub("准入门槛为 "+plan.min_trades+" 笔、"+plan.min_ids+" 只证券、"+plan.min_folds+" 个年度和 "+
            plan.min_months+" 个有效月。未附逐日交易状态或独立复核声明，不能作已验证结论。"),
          table(["证券","基准","行情起点","行情终点","计入日数","缺状态","缺基准"],watch.map(r=>{
            const c=cover.find(v=>v.id===r.meta.id);
            return [r.meta.symbol,r.meta.benchmark,r.first,r.last,c.days,c.missing_flags,c.missing_market];
          })),
          sub("单边费率 "+plan.fee_bps+" bp，滑点 "+plan.slippage_bps+" bp，卖出税 "+plan.sell_tax_bps+
            " bp。冻结记录 "+stats.lock),
          sub("版本目录 "+run.id+"。历史输入事后冻结仅保证本次可复算。"))
      ];
      results.replaceChildren(...rows);
    };
    group.onchange=target.onchange=section.onchange=render;
    render();
    return panel("验证结果",stack(row(field("分组",group),field("买点",target),field("对照",section)),results),
      btn("下载完整报告",()=>download("study-"+run.id+".md",run.report),"quiet"));
  }

  register("study",async ctx=>{
    const options=await api("research.options",{});
    const saved=select([["","选择研究版本"],...options.studies.map(x=>[x.id,versionLabel(x)])],"");
    const output=stack();
    const load=async()=>{
      if(!saved.value)return toast("请选择研究版本","warn");
      const run=await api("research.result",{id:saved.value});
      output.replaceChildren(studyView(run));
    };
    const history=row(field("本机记录",saved),btn("读取结果",load,"quiet"));
    const entries=ctx.demo?[["demo","三只模拟证券 · 合成日线"]]:poolOptions(options);
    if(!ctx.demo&&ctx.report?.rows?.length&&ctx.report?.evidence_lock?.datasets)entries.unshift(["archive","日报封存行情 · "+ctx.day]);
    if(!entries.length)return wrap(panel("个人研究",empty("缺少研究输入","请先在股票池导入标的与基准的 CSV，或选择含日线快照的个人日报。",
      btn("前往股票池",()=>go("pools"),"primary")),history),output);
    const source=select(entries,entries[0][0]);
    const signal=select(["B1","SB1","超级B1","B2","B3"].map(s=>[s,s]),"B1");
    const axis=select(Object.entries(splits),"trend");
    const fields={};
    const p=options.plan;
    function control(name,label,type,params={}) {
      const item=input(String(p[name]),{type,...params});
      fields[name]=item;
      return field(label,item);
    }
    const schedule=grid(control("start","训练起点","date"),control("test_start","样本外起点","date"),
      control("end","研究截止日","date"));
    const costs=grid(control("horizon","持有交易日","number",{min:2,max:250}),
      control("max_delay","最多延卖日","number",{min:0,max:30}),
      control("stop_pct","固定防线跌幅 %","number",{min:0.01,max:99,step:"any"}),
      ...[["fee_bps","单边费率 bp"],["slippage_bps","滑点 bp"],["sell_tax_bps","卖出税 bp"]].map(([name,label])=>
        control(name,label,"number",{min:0,max:1000,step:"any"})));
    const updateDate=()=>{
      if(ctx.demo)return;
      const pool=options.pools.find(q=>source.value==="pool/"+q.id);
      const day=pool?.latest||ctx.day;
      if(!day)return;
      fields.end.value=day;
      fields.test_start.value=day.slice(0,4)+"-01-01";
      fields.start.value=(Number(day.slice(0,4))-3)+"-01-01";
    };
    source.onchange=updateDate;
    updateDate();
    const execute=btn("冻结并运行验证",async()=>{
      const plan={};
      for(const [key,el] of Object.entries(fields)) {
        if(!el.value||!el.checkValidity())return toast("请检查日期、持有天数及费用","warn");
        plan[key]=el.type==="date"?el.value:Number(el.value);
      }
      if(!(plan.start<plan.test_start&&plan.test_start<=plan.end))return toast("需满足训练起点早于样本外起点，且不晚于截止日","warn");
      const payload={...sourceSpec(source.value,ctx),day:ctx.day,plan,confirmed:true};
      const text=source.selectedOptions[0].text+"，样本外区间 "+plan.test_start+" 至 "+plan.end+
        "，持有 "+plan.horizon+" 日。将离线冻结计划与行情、检验全部五类信号，写入本机独立版本。";
      if(!await confirm("确认研究范围",text,"开始验证"))return;
      const run=await api("research.study",payload);
      const item={id:run.id,day:run.plan.end};
      saved.add(new Option(versionLabel(item),item.id),1);
      saved.value=run.id;
      output.replaceChildren(studyView(run,signal.value,axis.value));
      output.scrollIntoView({block:"start"});
      toast("验证结果已保存");
    },"primary");
    return wrap(panel("样本外验证",stack(
      grid(field("数据范围",source),field("优先查看",signal),field("环境对照",axis)),
      schedule,expand("持有期、费用与防线",costs,sub("1 bp 为万分之一。未提供逐日停牌与涨跌停表，缺少交易限制状态时按可成交假设统计。")),
      row(execute,sub(ctx.demo?"模拟证券由重复序列生成，仅演示工作流程。":"只使用所选本地行情，股票池缺项需补齐后再运行。")),
      sub("冻结全组规则，保留所选视角的失败路径、未成交与无触发对照。修改计划会生成新版本。")),history),output);
  });
})();
