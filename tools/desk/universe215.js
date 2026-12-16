(() => {
  "use strict";
  const {api,h,btn,field,select,input,table,panel,tag,confirm,fmt,pct,row,div,stack,register}=Desk;
  const text=(...x)=>div("sub",...x);
  const fold=(title,node)=>h("details",{class:"lab-fold"},h("summary",null,title),node);
  const link=(label,url)=>h("a",{href:url,target:"_blank",rel:"noopener noreferrer"},label+" ↗");
  const call=(key,data={})=>api("universe215."+key,data);
  const grid=(...x)=>div("lab-grid",...x);
  function save(report, ext, original) {
    const data=ext==="md"?report.markdown:(original||JSON.stringify(report,null,2));
    const url=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
    h("a",{href:url,download:"Z-universe-"+report.sha256.slice(0,10)+"."+ext}).click();
    setTimeout(()=>URL.revokeObjectURL(url),1500);
  }
  function supplement(documentText,key,period) {
    if(!["TW","JP","US"].includes(key))return null;
    const data=JSON.parse(documentText),doc=data.review, info=doc[key], cur=info.periods[period];
    const scope=period==="early"?"2025 年":"2026 年 1 至 9 月";
    const d=key==="TW"?cur:cur.D;
    const summary=(name,x)=>[name,x.signals,x.observed,x.losses,fmt(x.excess,3),x.checked];
    const checks=table(["完整 B1","触发","可计价","亏损","平均超额（百分点）","端点已核"],
      [summary("原实验",d.before),summary("增补复算",d.after)]);
    const explain=key==="TW"?stack(
      text("两期共查 "+info.days+" 份证交所收盘表，核对了 "+info.accepted+" / "+info.total+
        " 个已计价 B1 的买卖端点。核对股票和基准均有实际交易，无法确定你的订单能按开盘价成交。"),
      text("只核原来可计价的 B1，未检验全部低 J 窗口或盘中临时交易限制。"),
      fold("查证交易日",stack(...Object.keys(info.sources).filter(s=>s.startsWith(scope.slice(0,4))).map(s=>link(s,info.sources[s].url)))))
      :stack(
        text("原名单和规则不变。有日线的证券增至 "+info.active+" / 60。同一证券不跨来源拼接。"),
        table(["证券","首日","末日","新增日线","停止边界","出处"],Object.entries(info.proof).map(([s,x])=>
          [s,x.first,x.last,x.rows,x.stop,row(...x.sources.map((p,i)=>link("来源 "+(i+1),p.url)))])),
        key==="JP"?text("5251.T、7125.T 的交易所月表未提供可用成交价。7125.T 于 2025 年 2 月 26 日摘牌。保留缺项。"):null,
        key==="JP"&&period==="early"?stack(
          text("260A.T 的形态于 7 月 18 日触发，此前已披露会计调查。7 月 30 日才决定退市，不能把事后决定提前用于筛选。"),
          row(link("4 月披露",doc.risk.inquiry),link("7 月退市决定",doc.risk.decision)),
          table(["新增信号","登记","模拟进入","模拟退出","个股净变化","基准净变化"],info.events.map(x=>
            [x.symbol,x.day,x.start,x.end,pct(x.net),pct(x.reference)]))):null);
    return panel(scope+" · 补充复算",stack(
      text("本表使用固定名单和原始单边 10 基点成本。下方原实验仍按最初资料展示。"),
      checks,explain,btn("导出增补核对记录",()=>save(data,"json",documentText),"quiet")));
  }
  function view(doc, key, period, local) {
    const region=doc.markets[key], part=region[period], counts=part.reasons, d=part.D.summary;
    const labels=doc.reasons;
    function items(obj) {
      return Object.entries(obj).map(([k,n])=>labels[k]+" "+fmt(n,0)).join(" · ")||"无";
    }
    const code=input("",{placeholder:"按代码筛选，如 MU"});
    const list=stack();
    function details(){
      const lines=region.members.filter(s=>s.includes(code.value.trim().toUpperCase())).map(s=>{
        const n=part.securities[s],origin=region.quotes[s];
        return [s,region.exits[s]||"—",region.missing_prices.includes(s)?"缺数据":
          Array.isArray(origin)?"补充来源":"主来源",n.unknown||0,n.c||0,n.d||0,n.priced||0,
          region.uncertain.includes(s)?"身份或期间待核":"—",
          origin?link("核查",Array.isArray(origin)?origin[0].url:origin.url):"—"];
      });
      list.replaceChildren(table(["代码","停止边界","价格","未知","仅低 J","B1","计价","复核","日线"],lines));
    }
    details();
    code.oninput=details;
    const both=part.complete_both;
    const funds=[];
    for(const [name,group] of [["低 J",part.C],["完整 B1",part.D]]){
      for(const [label,path] of [["全部起点",group.all],["共同起点",group.common]]){
        const ok=path.origin_days>0;
        funds.push([name,label,path.origin_days,path.pending,ok?pct(path.net):"—",ok?pct(path.reference):"—",
          ok?pct(path.exit_dd):"—",ok?pct(path.stress):"—"]);
      }
    }
    return stack(
      panel((local?"本机复算 · ":"随版历史实验 · ")+doc.labels[key],stack(
        row(tag(period==="late"?"2026 年 1 至 9 月":"2025 年"),tag("当地基准 "+region.benchmark),
          tag("单边 "+region.cost+" 基点"),tag(region.strict?"严格核对":"按假设计价","warn")),
        div("note caution",doc.caution),
        h("p",null,doc.methods[key]),
        text("历史池 "+fmt(region.pool,0)+" 个代码，抽取 "+region.instruments+" 个，"+region.active+" 个有价格。"+
          "另有 1 只基准。两期及预热共 "+fmt(region.rows,0)+" 行可用日线。"+
          (region.missing_prices.length?"整段缺失 "+region.missing_prices.join("、")+"。":"")),
        text("本段 "+part.sessions+" 个观察日，"+fmt(part.candidates,0)+" 个候选证券日。"+items(counts)+"。"),
        table(["信号","触发","可计价","有交易状态","亏损","净变化","相对基准（百分点）","间隔后数量","间隔后超额（百分点）"],
          [["低 J",part.C.summary],["完整 B1",d]].map(([label,v])=>[
            label,v.signals,v.observed,v.checked,v.losses,pct(v.average),fmt(v.excess),v.independent_n,fmt(v.independent)])),
        text("B1 去向 · "+items(d.counters)),
        text("当日收盘后判断，次日开盘进入，持有 20 个当地观察日后在下一开盘退出。"+
          "低 J 包含完整 B1。间隔后只保留同股同组首个信号并跳过随后 20 日。"),
        text("B1 可观察窗口最差单笔盘中不利变动 "+pct(d.worst)+"，单边摩擦再加 20 基点后的平均净变化 "+pct(d.stress)+"。")
      ),row(btn("导出 Markdown",()=>save(doc,"md")),btn("导出 JSON",()=>save(doc,"json")))),
      panel("资金与可比较性",stack(
        text("有 "+part.full_windows+" 个足期起点，两组都触发 "+part.both+" 个，全部可计价 "+both+" 个。"),
        table(["信号","起点口径","数量","未结笔数","累计净变化","同仓基准","到期回撤","压力净变化"],funds),
        text("初始资金等分 21 份，逐日轮转，当日入选证券等权。缺任一到期结果时累计值保留未知。"+
          "到期回撤只更新已到期窗口。共同起点经事后筛选，不能作为实盘表现。"))),
      panel("逐只证券与来源",stack(fold("查看 "+region.members.length+" 个历史代码",stack(field("代码",code),list)),
        fold("核对名单、终止交易与复算指纹",stack(
          ...Object.entries(region.sources).map(([k,v])=>row(link(k,v.url),text("采集 "+v.received))),
          ...Object.entries(doc.plan.extra_sources).filter(([k])=>key==="HK"?(k==="HK"||k.endsWith(".HK")):
            (key==="US"&&(["JNPR","DFS"].includes(k)||k.startsWith("SP")))).map(([k,v])=>link(k,v)),
          text("名单与行情文件的逐份指纹见 JSON。"),text("结果 "+doc.sha256))))));
  }
  register("universe215",async ctx=>{
    const released=await call("published");
    const {document:review}=await call("review");
    const market=select(Object.entries(released.labels),"US"),
      period=select([["late","2026 年 1 至 9 月"],["early","2025 年"]],"late"),
      cost=input("10",{type:"number",min:0,max:500,step:1}),
      strict=input("",{type:"checkbox"}),primary=input("",{type:"checkbox"}),
      upload=input("",{type:"file",accept:".csv,text/csv"}),out=stack(),msg=text("");
    let local=null,stop=false,busy=false;
    function show(){
      const doc=local?.markets[market.value]?local:released;
      const extra=doc===released?supplement(review,market.value,period.value):null;
      out.replaceChildren(...[extra,view(doc,market.value,period.value,doc!==released)].filter(Boolean));
    }
    market.onchange=()=>{local=null;show();};
    period.onchange=show;
    const home=btn("查看随版结果",()=>{local=null;show();});
    const pause=btn("停止后续下载",()=>{stop=true;msg.textContent="正在完成当前小批次…";});
    pause.disabled=true;
    async function calculate(download){
      if(busy)return;
      const file=upload.files[0];
      if(file&&file.size>5000000)throw Error("状态文件超过 5 MB。");
      if(!cost.value||!cost.checkValidity())throw Error("请填 0 至 500 的整数基点。");
      const region=market.value;
      if(download&&!await confirm("下载历史行情",
        "向 Yahoo Finance 请求该地固定代码。补充来源可能访问腾讯、台湾证券交易所和 Naver。只传代码和日期，原件保存在本机。每地约需数分钟。请先核实取用权限。","下载并复算"))return;
      const params={market:region,cost:Number(cost.value),strict:strict.checked,recover:!primary.checked,status:file?await file.text():""};
      busy=true;stop=false;pause.disabled=!download;
      const nodes=[market,upload,strict,primary,cost,home];
      nodes.forEach(el=>{el.disabled=true;});
      try{
        if(download){
          let offset=0,total=61;
          while(offset<total){
            if(stop||!out.isConnected){msg.textContent="已停止，原件保留。下次复用缓存。";return;}
            msg.textContent="已核对 "+offset+" / "+total+" 个代码。缺历史时保留未知。";
            const progress=await call("fetch",{market:region,recover:params.recover,confirmed:true,offset});
            offset=progress.next;total=progress.total;
          }
        }
        if(!out.isConnected)return;
        msg.textContent="正在按本机资料复算…";
        local=await call("replay",params);
        msg.textContent="本机复算完成，请先核对缺项。";show();
      }catch(error){
        msg.textContent="复算未完成，当前显示上次结果。已下载原件保留，可稍后重试。";
        throw error;
      }finally{busy=false;pause.disabled=true;nodes.forEach(el=>{el.disabled=false;});}
    }
    const option=ctx.demo?text("本页是实际历史资料的回放，默认离线。切到「个人研究」可下载固定名单的行情重算。"):
      fold("在本机下载或重算",stack(
        grid(field("单边总成本（基点）",cost),field("状态 CSV（可选）",upload)),
        row(field("缺交易状态不计价",strict),field("仅主行情来源",primary)),
        text("CSV 表头 symbol,date,state,known_on,source。状态 open、halt、no_buy、no_sell 或 delist。"+
          "日期 YYYY-MM-DD，来源需公开 HTTPS 链接。严格模式要求标的和基准入场及退出日均有状态。"),
        text("已缓存同批原件会复用。单独重新取数请按使用指南另开目录。"),
        row(btn("下载并复算",()=>calculate(true),"primary"),btn("用缓存复算",()=>calculate(false)),pause),msg));
    show();
    return div("lab stack",panel("选择历史样本",stack(grid(field("选择市场",market),field("选择区间",period)),option),home),out);
  });
})();
