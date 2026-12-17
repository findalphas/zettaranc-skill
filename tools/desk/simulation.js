(() => {
  "use strict";
  const {api,h,btn,field,select,input,table,panel,tag,confirm,go,fmt,pct,row,div,stack,plain,register,toast}=Desk;
  const text=(...s)=>div("sub",...s), grid=(...s)=>div("lab-grid",...s);
  const card=(label,value,note)=>div("lab-fact",text(label),h("b",null,value),text(note));
  const fold=(title,body,open=false)=>h("details",{class:"lab-fold",open},h("summary",null,title),body);
  const warn=(...s)=>div("note caution",...s);
  const pick=(accept=".csv")=>input("",{type:"file",accept});
  const tick=()=>input("",{type:"checkbox"}), date=(value="")=>input(value,{type:"date"});
  const kinds={bar:"日线",buy:"新增计划",sell:"减仓计划",seed:"期初持仓",cash:"出入金",stop:"上调防线",
    cancel:"撤销计划",dividend:"税后分红",split:"拆合股",settle:"清算",watch:"观察",tick:"空仓推进",received:"分红到账"};
  const side={buy:"买入",sell:"卖出",settle:"清算"};
  const call=(name,obj={})=>api("sim215."+name,obj);
  const bases={raw:"原始价",split:"拆股调整",qfq:"前复权",total:"总回报"};
  const markets={CN:"沪深",HK:"香港",US:"美国",TW:"台湾",JP:"日本",KR:"韩国"};
  const fileSave=(name,content)=>{
    const data=typeof content==="string"?content:JSON.stringify(content,null,2);
    const url=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
    h("a",{href:url,download:name}).click();setTimeout(()=>URL.revokeObjectURL(url),2000);
  };
  async function read(f){
    if(!f.files[0])return "";
    if(f.files[0].size>6000000)throw Error("单份文件超过 6 MB，请分批导入。");
    return f.files[0].text();
  }
  function history(rows,headers,render){
    const area=stack(),pageSize=40;
    let page=0;
    const draw=()=>{
      const count=Math.ceil(rows.length/pageSize);
      const actions=row(text(rows.length+" 条，最新在前"),
        page?btn("上一页",()=>{page--;draw()}):null,
        count>1?text((page+1)+" / "+count):null,
        page+1<count?btn("下一页",()=>{page++;draw()}):null);
      const end=rows.length-page*pageSize;
      area.replaceChildren(actions,table(headers,rows.slice(Math.max(0,end-pageSize),end).reverse().map(render)));
    };
    if(rows.length)draw();else area.append(text("尚无记录"));
    return area;
  }
  function chart(values){
    if(values.length<2)return text("至少推进两个账户日后显示曲线。");
    const svg=(name,attrs,content)=>{
      const el=document.createElementNS("http://www.w3.org/2000/svg",name);
      for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
      if(content!=null)el.textContent=content;
      return el;
    };
    const plot=svg("svg",{viewBox:"0 0 720 174",role:"img","aria-label":"账户时间加权变化和基准曲线，完整数字见逐日复核",width:"100%"});
    const series=values.flatMap(v=>[v.change,v.benchmark]).filter(Number.isFinite);
    const max=Math.max(...series,0),min=Math.min(...series,0);
    const y=n=>14+121*(max-n)/(max-min||1);
    for(const v of new Set([min,max,0])){
      plot.append(svg("line",{x1:80,x2:714,y1:y(v),y2:y(v),stroke:v===0?"#7895a7":"#dbe4eb"}));
      if(v!==0||Math.min(Math.abs(y(0)-y(max)),Math.abs(y(0)-y(min)))>15)
        plot.append(svg("text",{x:0,y:y(v)+4,"font-size":12,fill:"#465e70"},pct(v)));
    }
    for(const [key,color] of [["benchmark","#ab7233"],["change","#04735f"]]){
      let path="",move=true;
      values.forEach((v,i)=>{
        if(v[key]==null){move=true;return}
        path+=(move?"M":"L")+(80+i/(values.length-1)*634).toFixed(2)+" "+y(v[key]).toFixed(2)+" ";
        move=false;
      });
      if(path)plot.append(svg("path",{d:path,fill:"none",stroke:color,"stroke-width":2.5}));
    }
    plot.append(svg("text",{x:80,y:159,"font-size":12},values[0].date),
      svg("text",{x:714,y:159,"text-anchor":"end","font-size":12},values[values.length-1].date));
    return plot;
  }

  function controls(r){
    const c=r.controls;
    const rules=r.orders.flatMap(x=>["close_check","open_check"].filter(k=>x[k]).map(k=>({
      ...x[k],order:x.id,symbol:x.symbol,stage:k==="close_check"?"收盘":"开盘"})));
    const concentrations=[...c.stocks.map(v=>({...v,group:"单股"})),...c.sectors.map(v=>({...v,group:"行业"}))];
    const count=concentrations.filter(v=>v.over).length;
    return stack(
      r.legacy||r.legacy_batches?warn("包含旧协议。旧批次按原规则复算，保留旧风险数字。新增批次使用新版规则。旧关联买点无法确认或一键订单缺原金额凭证时停止新增，自动跟踪需重新开启。"):null,
      c.benchmark_block?warn(c.benchmark_block+" 起基准跳变待核，暂停相对比较。请核对拆股、派息和价格口径，另建账户重演。"):null,
      c.blocked?warn("受阻或已触线市值 "+fmt(c.blocked)+"。"+
        (r.legacy?"旧规则可能低估剩余风险。":"按跌幅 "+r.config.blocked_shock+"% 和原防线取更大损失，含卖出成本。")+
        (r.config.strict&&!r.legacy?"解除前暂停新增。":"")):null,
      count?warn(count+" 项单股或行业权重超限。请在下方查看，不会自动减仓。"):null,
      fold("资金约束与集中度",stack(
        text("保留现金至少 "+fmt(c.cash_min)+"，风险余量 "+fmt(c.risk_left)+"。按持仓市值计权，行业取录入值，未穿透基金。"),
        history(concentrations,["类别","对象","市值","占净值","上限","状态"],
          x=>[x.group,x.name,fmt(x.amount),pct(x.weight),pct(x.cap),x.over?"超限":"范围内"]),
        text("成交量参与上限 "+(r.config.participation?pct(r.config.participation):"未启用")+"。开盘只读前日量，个人额度与账户余量同时约束，显示的金额均为当时可用上限。"),
        history(rules,["编号","证券","时点","价格","股数","个人风险","个人金额","账户风险","可用现金","单股余量","行业余量","量限股数","风险计价","新增风险含费","约束原因"],
          x=>[x.order,x.symbol,x.stage,fmt(x.price,4),x.shares,fmt(x.personal?.budget),fmt(x.personal?.allocation),
            fmt(x.risk_left),fmt(x.cash_left),fmt(x.stock_left),fmt(x.sector_left),x.volume_limit??"—",fmt(x.risk_price),fmt(x.estimated_loss),x.reason||(x.stressed?"按跌停压力复核":"计划以内")]))),
      fold("持仓压力测试",stack(text("假定所有在持证券同时从标记价下跌。受阻部分已包含在全部损失中。现金与应收金额保持不变，不假设立即成交。"),
        table(["假定跌幅","受阻部分损失","全部在持损失","压力后净值"],
          c.stress.map(x=>[pct(x.drop),fmt(x.blocked_loss),fmt(x.loss),fmt(x.nav)])))),
      fold("现金与错失机会",stack(
        text("前日现金若跟随基准的逐日差额合计 "+fmt(c.cash_gap)+"，覆盖 "+c.gap_days+" 天。正值表示持现少赚，负值表示少亏。缺端点不计入。"),
        text("未完全买入计划 "+c.missed.length+" 次，次日可观察 "+c.observed+" 次，其中涨 "+c.up+" 次、跌 "+c.down+" 次，开盘到收盘平均 "+pct(c.mean)+"。尚待下一日核对 "+c.unobserved+" 笔。未报价的旁观记录可在同日补价。无成本、无仓位权重，不能加到账户收益里。"),
        history(c.missed,["计划","日期","证券","未完全执行原因","状态","次日开收盘变化"],
          x=>[x.order,x.date,x.symbol,x.state,x.flag,pct(x.change)])))
    );
  }

  function report(r,preview=false){
    const cfg=r.config, end=r.curve[r.curve.length-1], stamp=r.day||"尚未推进", c=r.currency;
    const name=r.id+" · "+markets[cfg.market]+" · "+stamp+" · "+c;
    const files=row(btn("导出报告",()=>fileSave("sim-"+r.id+".md",r.markdown)),
      btn("导出 JSON",()=>fileSave("sim-"+r.id+".json",r)));
    const details=stack();
    const original=async link=>{
      const saved=await api("lab.saved",{fingerprint:link.source});
      details.replaceChildren(fold("原始一键研究报告",h("pre",null,saved.markdown),true));
      details.scrollIntoView({block:"start"});
    };
    const linked=[...r.orders.filter(o=>o.link).map(o=>o.link),...r.actions.filter(x=>x.link).map(x=>x.link)]
      .sort((a,b)=>a.date.localeCompare(b.date));
    const references=r.batches.flatMap(b=>b.references||[]);
    const actionHints=references.flatMap(x=>x.actions.map(v=>({...v,symbol:x.symbol})));
    return panel(name,stack(
      row(tag(r.demo?"教学演练":cfg.forward?"前瞻登记":"补录重演",r.demo?"warn":""),
          tag(bases[cfg.basis]),tag(cfg.strict?"缺交易状态阻断成交":"缺交易状态按可成交估计","warn"),
          preview?tag("未保存","warn"):files),
      div("lab-facts",
        card("模拟净值",fmt(r.nav),"净投入 "+fmt(r.net_in)),
        card("现金",fmt(r.cash),"应收股息 "+fmt(r.unpaid)),
        card("累计损益",fmt(r.pnl),"费用 "+fmt(r.fees)+" · 滑点 "+fmt(r.slippage)),
        card("时间加权变化",pct(r.change),"最大回撤 "+pct(r.dd))),
      row(tag("持仓风险 "+fmt(r.risk)+" · "+pct(end?.risk_pct)+" / 预算 "+cfg.risk+"%",end&&end.risk_pct>cfg.risk?"warn":""),
          tag(cfg.benchmark?"相对 "+cfg.benchmark+" "+(r.excess==null?"待核":fmt(r.excess)+" 个百分点"):"未指定基准")),
      controls(r),
      r.day?stack(row(tag("绿线 · 账户"),cfg.benchmark?tag("棕线 · "+cfg.benchmark,"warn"):null),
        chart(r.curve),text("出入金按期末处理。基准按输入的拆股与净派息调整，缺少端点时留空。")):null,
      text("已推进 "+r.verified_days+" 日，其中有判断或操作 "+r.plan_days+" 日。成交 "+r.fills.length+
        " 笔，缺状态假定成交 "+r.assumed+" 笔。当前等待 "+(r.pending.join("、")||"无")+"。"),
      r.late.length?warn("最后推进日后有 "+r.late.length+" 个已收盘交易日待补。请从 "+r.late[0]+" 开始，不能跳过持仓行情。"):null,
      r.day&&!r.next?warn("后续交易日历不全，需补充完整年度会话表。"):null,
      cfg.forward&&r.deadline?text("当前收盘计划登记截至下个开盘前，UTC "+r.deadline):null,
      fold("持仓明细 · "+r.positions.length+" 批",history(r.positions,
        ["证券","开仓","数量","每手","均价含费","标记价","防线","浮动损益","风险","受阻状态","持有日","行业"],
        x=>[x.symbol,x.date,x.qty,x.lot,fmt(x.basis/x.qty,4),fmt(x.mark,4),fmt(x.stop,4),fmt(x.gain),fmt(x.risk),x.locked||"—",x.age,x.sector]),true),
      fold("计划与未成交原因 · "+r.orders.length,history(r.orders,
        ["编号","判断日","证券","方向","指定股数","计划股数","模拟成交","状态","依据"],
        x=>[x.id,x.date,x.symbol,side[x.side],x.requested??"—",x.qty,x.filled,x.state,x.reason]),true),
      fold("成交与费用 · "+r.fills.length,history(r.fills,["计划","日期","证券","方向","股数","开盘或净清算价","含滑点价格","费用","已实现","余额","状态"],
        x=>[x.order,x.date,x.symbol,side[x.side],x.qty,fmt(x.open,4),fmt(x.price,4),fmt(x.fees),fmt(x.gain),fmt(x.cash),x.assumed?"假定成交":"按录入状态"])),
      fold((cfg.forward?"前瞻":"补录")+"分段复核",stack(
        text("从首日收盘起按固定交易日数分组。均值只统计已满窗口，假定成交和停牌列包括末尾未满段。新批次将持仓仅收盘停牌也计入停牌窗口。"),
        table(["交易日","完整段","未满段","亏损段","含假定成交","含停牌","均值","有基准","平均超额（百分点）"],
          r.intervals.map(v=>[v.horizon,v.complete,v.partial,v.losses,v.assumed,v.stale,pct(v.mean),v.paired,fmt(v.excess)])),
        text("交易日按实际推进的账户日计算。各期限之间存在重叠，不能据此推断未来收益。每一段的起止日期见导出 JSON。"))),
      fold("损益平衡与卖出统计",stack(
        text("卖出或清算 "+r.audit.closed+" 笔。按分摊成本，盈利 "+r.audit.gains+" 笔，亏损 "+r.audit.losses+
          " 笔。分红单列，分笔退出会重复统计同一持仓。"),
        table(["已实现","当前浮动","加股息","扣期初浮动","累计损益","核对差额"],[[r.audit.realized,r.audit.open_pnl,
          r.audit.dividends,r.audit.opening_gain,r.pnl,r.audit.residual].map(v=>fmt(v,4))]))),
      fold("逐日复核",history(r.curve,["日期","净值","现金","现金占比","在持市值","净出入金","日损益","当日变化","受阻市值","未结单","现金少赚","风险","累计变化","基准","回撤"],
        x=>[x.date,fmt(x.nav),fmt(x.cash),pct(x.cash_pct),fmt(x.market_value),fmt(x.flow),fmt(x.gain),pct(x.day_pct),fmt(x.held_back),
          x.pending??"—",fmt(x.cash_gap),pct(x.risk_pct),pct(x.change),pct(x.benchmark),pct(x.drawdown)])),
      fold("账户事件与观察",history(r.actions,["日期","事件","证券","金额或参数","说明"],
        x=>[x.date,kinds[x.kind],x.symbol||"—",fmt(x.amount,4),x.note])),
      r.notes.length?fold("待核与限制 · "+r.notes.length,history(r.notes,["日期","标的","说明"],x=>[x.date,x.symbol,x.message]),true):null,
      linked.length?fold("关联原判断",stack(history(linked,["日期","证券","入口","原版本","信号","判断","依据指纹"],
        x=>[x.date,x.symbol,x.channel,x.rule_version,x.signal,x.reason,
          x.channel==="一键研究"&&!r.imported?btn("原报告",()=>original(x)):text((x.source||x.id).slice(0,20))]),details)):null,
      actionHints.length?fold("公开批次中的公司行动 · 需核实",stack(
        warn("各日线已经按拆股调整。股息及其他分派未自动计入。需自行核实净额与到账日。"),
        history(actionHints,["证券","日期","事件","参考值"],x=>[x.symbol,x.day,x.kind,fmt(x.value,6)])),true):null,
      references.length?fold("读取的本机公开资料",history(references,
        ["证券","区间","行数","采集时刻","批次指纹"],x=>[x.symbol,x.first+" 至 "+x.last,x.rows,x.received,x.digest])):null,
      fold("账户规则、资料与记录校验",stack(text("初始现金 "+fmt(cfg.cash)+"，单股 "+cfg.cap+"%，行业 "+
          cfg.sector_cap+"%，保留现金 "+cfg.reserve+"%，持有 "+(cfg.days||"不限")+" 日。"),
        text("双边各收 "+cfg.fee+" 基点，每笔最低 "+cfg.minimum+"，单边滑点 "+cfg.slip+" 基点，卖出税费 "+cfg.tax+" 基点。"),
        text("最近登记 "+r.recorded+" · 链头 "+r.head),r.imported?text("备份重演 "+r.imported):null,
        history(r.batches,["登记时点","数据来源","起始日","截止日","行数","协议"],x=>[x.recorded,x.source,x.first,x.last,x.rows,x.schema])))));
  }

  async function apply(body,area){
    const r=await call("preview",body);
    const save=btn("确认保存到本机",async()=>{
      if(!await confirm("保存连续模拟账户","确认 "+r.id+" 的账户规则、资金和计划。已封存事件不覆盖。仅为模拟，不会发出订单。","确认保存"))return;
      await call("save",{...body,confirmed:true,token:r.token});
      toast("已保存到本机");
      go("sim215",{id:r.id});
    },"primary");
    area.replaceChildren(panel("预览 · 待确认",stack(text("以下按点击预览时的输入试算。若继续修改，请重新预览。"),
      row(save,btn("取消预览",()=>area.replaceChildren())))),report(r,true));
    area.scrollIntoView({block:"start"});
  }

  function newAccount(info){
    const id=input("",{placeholder:"如 STUDY01",maxLength:40});
    const market=select(Object.entries(markets),"US");
    const basis=select(Object.entries(bases),"raw");
    const forward=tick(), strict=tick(), calendar=pick(), backup=pick(".json");
    const controls={},preview=stack(),coverage=text();
    const settings=[["cash","期初现金",100000],["risk","总风险上限 %",2],["cap","单股上限 %",20],
      ["sector_cap","行业上限 %",40],["reserve","保留现金 %",10],["days","持有交易日，0 不限",20],
      ["fee","每边手续费，基点",5],["minimum","每笔最低手续费",0],["slip","每边滑点，基点",5],
      ["tax","卖出额外税费，基点",0],["benchmark","同市场基准（选填）",""],
      ["blocked_shock","受阻压力跌幅 %",20],["participation","成交量参与上限 %，0 不启用",0]];
    const fields=settings.map(([key,name,start])=>{
      const el=controls[key]=input(start,{inputMode:key==="benchmark"?"text":"decimal"});
      return field(name,el);
    });
    function refresh(){
      coverage.textContent="计价币种 "+info.currencies[market.value]+" · 内置交易年表 "+info.years[market.value].join("、");
    }
    market.onchange=refresh;refresh();
    const uid=()=>id.value.trim().toUpperCase();
    const start=btn("预览新账户",async()=>{
      const config={market:market.value,basis:basis.value,strict:strict.checked,forward:forward.checked};
      for(const [key,v] of Object.entries(controls))config[key]=v.value.trim();
      await apply({id:uid(),config,calendar:await read(calendar)},preview);
    },"primary");
    return stack(panel("新建账户",stack(
      text("不同市场或复权口径请分开建账。设置保存后固定。初次建议用补录账户跟随演练。"),
      grid(field("新账户编号",id,"英文字母开头，数字、字母或短横线"),field("所属市场",market),field("价格口径",basis)),
      coverage,
      grid(...fields.slice(0,5),fields[10]),
      grid(field("仅前瞻登记",forward,"上个收盘后至下次开盘前登记。不能事后补单。"),field("缺交易状态阻断成交",strict,"已有受阻或触线持仓时暂停新增。开盘已知跌停的标的也不新增。")),
      grid(...fields.slice(11)),
      text("受阻跌幅设 1 至 100。启用参与上限后，成交量按股填写，次日按前日量限制交易。前日量不明或不足一手时暂停。"),
      fold("持有期、成本与额外会话表",stack(grid(...fields.slice(5,10),field("自备完整交易年表",calendar)),
        text("费用是演练参数。自备表列名 date,open,available,source，每个日历日一行。"))),
      start,
      fold("载入账户备份",stack(text("使用新编号。恢复为独立补录账户，保留事件并重新计算，不继承自动授权。"),
        grid(field("备份 JSON",backup)),btn("预览恢复",async()=>apply({id:uid(),backup:await read(backup)},preview)))))),
      preview);
  }

  function inputPanel(r,study){
    const list=[], staged=stack(), preview=stack(), links=[];
    const kind=select(Object.entries(kinds).filter(([k])=>k!=="received"),"bar");
    const day=date(r.next||r.day||""),sym=input("",{placeholder:"代码含市场后缀"});
    const note=input("",{placeholder:"如公司披露、公示或个人观察"});
    const source=input("本机录入"), target=stack(), form=stack();
    const keys={bar:["open","close","volume","flag","close_flag"],buy:["qty","stop","lot","sector","days"],
      sell:["qty"],seed:["qty","cost","stop","lot","sector","days"],cash:["amount"],
      dividend:["amount","pay"],split:["ratio","lot"],settle:["amount"],stop:["stop"]};
    const labels={qty:"股数",stop:"防线",lot:"每手股数",sector:"行业",days:"持有交易日",open:"开盘价",
      close:"收盘价",volume:"成交量（股）",cost:"原含费成本",flag:"开盘已知状态",close_flag:"收盘状态变化",pay:"到账日",ratio:"拆后股数比（如 2）"};
    const amounts={cash:"入金正数，出金负数",dividend:"每股税后分红",settle:"每股净清算额"};
    const hints={buy:"股数空白时按账户上限试算。行业留空、未知、未分类合并计入同一上限。开盘按登记顺序复核共享资金。",
      seed:"会额外计入起始净值。需首日收盘价及低于收盘的防线。",
      dividend:"按除息前持仓计，到账日缺省为除息日。基准派息以除息日每股净额计入对照，不增加账户现金。",cash:"按当日收盘后处理，不影响当天开盘撮合。",
      tick:"当天既无持仓也无委托时使用。",split:"仅原始价适用。行动与同日行情一起提交，填基准代码可登记基准拆股。已核实的大幅原价变动可填 1 并注明依据。",
      bar:"请核对价格口径与账户一致。开盘状态未核实请留空。盘后才知道的涨跌停只填收盘状态。全天停牌可留空开收盘。收盘停牌的标记价仅供估值，不确认新触线或新增买入。",sell:"股数空白为全卖，默认先进先出。"};
    let inputs={};
    function refresh(){
      const k=kind.value;
      inputs={};
      const items=(keys[k]||[]).map(key=>{
        const el=inputs[key]=(key==="flag"||key==="close_flag")?select([["",key==="flag"?"未核实":"沿用开盘状态"],["open","可交易"],["halt","停牌"],["limit_up","涨停"],["limit_down","跌停"]]):
          key==="pay"?date():input("",{inputMode:key==="sector"?"text":"decimal"});
        return field(key==="amount"?amounts[k]:labels[key],el);
      });
      form.replaceChildren(grid(field("操作",kind),field("当地交易日",day),
        ["cash","tick"].includes(k)?null:field("标的",sym),...items,field("依据或说明",note)),text(hints[k]||""));
    }
    kind.onchange=refresh;refresh();
    function draft(){
      preview.replaceChildren();
      const n=list.length+links.length;
      if(!n){staged.replaceChildren(text("暂未加入记录。可手动逐项加入，也可直接上传 CSV。"));return}
      staged.replaceChildren(text("本次待提交 · "+n+" 条，数据文件将在预览时一并读取。"),
        table(["日期","对象","记录","参数","操作"],[...list,...links].map((x,i)=>{
          const a=i<list.length?list:links;
          return [x.date,x.symbol||"—",x.kind?kinds[x.kind]:x.channel,
            x.kind?Object.entries(x).filter(([k])=>!["kind","date","symbol"].includes(k)).map(([k,v])=>(labels[k]||k)+" "+v).join(" · "):x.signal,
            btn("移除",()=>{a.splice(a.indexOf(x),1);draft()})];
        })));
    }
    draft();
    const add=btn("加入本次",()=>{
      const k=kind.value,obj={kind:k,date:day.value};
      if(!day.value)throw Error("请选择交易日");
      if(!["cash","tick"].includes(k))obj.symbol=sym.value.trim();
      for(const [key,el] of Object.entries(inputs))if(el.value.trim())obj[key]=el.value.trim();
      if(note.value.trim())obj.note=note.value.trim();
      list.push(obj);draft();toast("已加入，预览确认后才会保存");
    });
    const files=[], area=stack();
    function fileRows(){
      area.replaceChildren(...files.map(f=>grid(field("日线代码",f.symbol),field("日线 CSV",f.data),
        btn("移除该文件",()=>{files.splice(files.indexOf(f),1);fileRows()}))));
    }
    const addFile=()=>{files.push({symbol:input(),data:pick()});fileRows()};
    addFile();
    const from=date(r.next||r.day||""),through=date(),csv=pick(),calendar=pick();
    const cached=input("",{placeholder:"如 MU.US, NVDA.US"});
    const load=btn("读取同市场的未关联判断",async()=>{
      const res=await call("decisions",{id:r.id});
      if(study)res.items=res.items.filter(x=>x.source===study&&x.channel==="一键研究");
      target.replaceChildren(res.items.length?table(["日期","证券","来源","资格","结果","说明","操作"],
        res.items.map(x=>[x.date,x.symbol,x.channel,x.mode,x.passed&&!x.close_halted?x.signal:"留作观察",x.close_halted?"判断日收盘停牌":x.reason,
          btn("关联",()=>{if(!links.some(y=>y.id===x.id)){links.push(x);draft()}})])):text(study?"当前账户没有匹配指纹的可关联判断。请核对市场、复权口径、日期、登记和已关联记录。":"未找到可用判断"));
    });
    const examine=btn("预览账户变动",async()=>{
      const bars=[];
      for(const f of files)if(f.data.files.length)bars.push({symbol:f.symbol.value.trim(),csv:await read(f.data)});
      await apply({id:r.id,head:r.head,source:source.value.trim(),rows:list,decisions:links.map(v=>v.id),
        bars,from:from.value,through:through.value,symbols:cached.value.trim().split(/[,，\s]+/).filter(Boolean),
        csv:await read(csv),calendar:await read(calendar)},preview);
    },"primary");
    return stack(panel("推进账户",stack(
      text("先加入当日日线和计划，也可以一次载入多日文件。开盘按昨晚的计划先卖后买，收盘检查防线。"),
      fold("手动录入日线、计划与公司行动",stack(form,add),true),
      fold("载入全球资料或日线 CSV",stack(
        text("起止日仅过滤本机公开日线和下方单标的日线文件。整批事件按自身日期处理。"),
        grid(field("日线起始日",from),field("日线截止日",through)),
        r.config.basis==="split"?field("读取本机全球资料中的证券",cached,"填入已采集的同市场代码，逗号分隔。须指定起止交易日，若账户基准与批次相同会一并载入。"):
          text("从全球资料直接载入只适用于拆股调整账户。其他口径请使用同口径 CSV。"),
        text("表头 date,open,high,low,close,volume，可加开盘已知状态 flag 及收盘变化 close_flag。若含证券代码列，须与所选标的一致。可与上方批次一起提交。"),area,btn("再加一只",addFile))),
      fold("关联一键研究或收盘任务",stack(text("请同时提供原判断日线。同时复核原计划股数、金额与风险上限。未通过的判断只留痕。"),load,target),!!study),
      grid(field("整批事件 CSV",csv,"含 date、kind 和对应参数"),field("批次来源",source)),
      fold("补充未来年度会话表",grid(field("交易年表 CSV",calendar))),
      staged,examine)),preview);
  }

  function manage(r,info){
    const toggle=btn(r.automatic?"停用自动跟踪":"启用自动跟踪",async()=>{
      if(!await confirm("收盘任务联动","仅在已授权收盘日报和原模拟登记成功后，"+
        (r.automatic?"停止联动本账户。":"追加本账户的同市场判断和日线，按账户资金模拟。不会增加行情请求，不连接券商。")))return;
      await call("auto",{id:r.id,head:r.head,enabled:!r.automatic,confirmed:true});
      go("sim215",{id:r.id});
    });
    const backup=btn("下载账户备份",async()=>{
      if(await confirm("导出未加密备份","含个人计划和本机记录，文件请勿公开。"))
        fileSave("sim-backup-"+r.id+".json",await call("export",{id:r.id}));
    });
    const at=input(r.recorded),past=stack();
    return panel("管理与审计",stack(
      row(backup,btn("新建或从备份恢复",()=>go("sim215",{new:"1"}))),
      fold("回到某次登记时刻",stack(field("登记时点，含时区",at),
        btn("查看历史截面",async()=>past.replaceChildren(report(await call("show",{id:r.id,at:at.value.trim()})))),past)),
      fold("与已授权的收盘任务联动",stack(text("在自动化中心设置同一市场、同一复权口径的日报，并在一键研究的模拟账本启用自动登记。仅在两项成功后同步。"),
        text("请使用覆盖所有持仓的同一观察池。缺资料、连续交易日中断或尚未核实的公司行动需手动处理。"),
        r.automatic||r.config.forward&&!["JP","TW"].includes(r.config.market)&&!r.calendar_years.length?
          toggle:text("仅支持使用项目日历的沪深、港、美、韩前瞻账户。其他账户请手动推进。")))));
  }
  register("sim215",async ctx=>{
    const info=await call("list");
    const sample=btn("下载五日演练 CSV",()=>fileSave("sim-demo.csv",info.csv));
    const out=div("lab stack");
    if(ctx.demo){
      const r=await call("show");
      out.append(panel("两只股票如何共用一笔钱",stack(
        text("两笔计划各自通过，但开盘时共用资金与风险上限，第二笔只成交 194 股。第一笔在收盘触线，次日开盘退出。"),
        text("第二只股票随后拆股、派息并减仓。查看下方计划、账户事件和逐日净值，核对入金与出金为什么不算投资收益。"),
        row(sample,btn("查看原单笔模拟",()=>go("lab",{tab:"paper"}))))),report(r));
      return out;
    }
    const id=info.ids.includes(ctx.params.id)?ctx.params.id:info.ids[0];
    const study=/^[0-9a-f]{64}$/.test(ctx.params.study)?ctx.params.study:"";
    const choose=select(info.ids,id);choose.onchange=()=>go("sim215",{id:choose.value,...(study?{study}:{})});
    if(study)out.append(panel("只核对指定研究",stack(text("指纹 "+study+"。下方「关联一键研究或收盘任务」只会显示这份已登记的判断。仍需核对当日行情和账户限制。"),
      row(btn("显示所有判断",()=>go("sim215",{id:id||""})),btn("研究快照",()=>go("records216"))))));
    out.append(panel("个人连续模拟",stack(
      text("每个账户独立使用一个市场和一种币种。仅在本机保存，没有券商连接。"),
      row(info.ids.length?field("切换账户",choose):null,
          btn("新建账户",()=>go("sim215",{new:"1"})),
          info.ids.length&&ctx.params.new?btn("返回账户",()=>go("sim215",{id})):null,
          sample))));
    if(!id||ctx.params.new){
      const area=stack();
      out.append(panel("第一次使用",stack(
        text("可以先建立教学账户。点击下方按钮预览初始参数，保存后在「整批事件 CSV」选择刚下载的演练文件，再点「预览账户变动」。"),
        btn("使用演练参数",async()=>apply({id:"PRACTICE",config:info.sample},area)))),
        area,newAccount(info));
    }else{
      const r=await call("show",{id});
      out.append(report(r),inputPanel(r,study),manage(r,info));
    }
    return out;
  });
})();
