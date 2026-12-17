(() => {
  "use strict";
  const {api,h,btn,field,select,input,table,panel,tag,confirm,go,fmt,pct,row,div,stack,register}=Desk;
  const sub=(...xs)=>div("sub",...xs),grid=(...xs)=>div("lab-grid",...xs);
  const bold=s=>h("b",null,s);
  const fold=(name,node,open=false)=>h("details",{class:"lab-fold",open},h("summary",null,name),node);
  const caution=s=>div("note caution",s);
  const card=(name,value,note)=>div("lab-fact",sub(name),bold(value),sub(note));
  const names={"DRAM.US":"DRAM.US · 存储 ETF","000660.KS":"SK 海力士","MU.US":"美光","005930.KS":"三星电子"};
  const products=["DRAM","HBM","NAND"];
  const template="product,date,published,sku,unit,spot,contract,bits,stock,capacity,yield_pct\n";
  function save(name,data){
    const url=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
    h("a",{href:url,download:name}).click();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
  const link=(r,id)=>h("a",{href:r.sources[id-1].url,target:"_blank",rel:"noopener noreferrer"},"原件 "+id);
  const rate=v=>typeof v==="string"?v:v==null?"未量化":pct(v);
  function historyPanel(r){
    const a=r.historical;
    if(!a.groups.length&&!a.episodes.length&&!a.annual.length)return null;
    const worst=[...a.spans].sort((u,v)=>u.price-v.price)[0];
    return panel("下行周期与反转 · "+r.product,stack(
      sub("不同频率各算各的。行业报道按发布日展示，机构预测和季度回顾均不计入现货与合约的月度配对。"),
      a.groups.length?table(["海力士区间","量价齐备季数","降价季","量价同降","量增抵价","联动中位数"],
        a.groups.map(g=>[g.start+"–"+g.end,g.observed,g.count,g.both_down,g.offset,fmt(g.median)])):null,
      worst?div("note","已观察到的最大连续降价区间 "+worst.first+" 至 "+worst.last+"。厂商混合均价 "+pct(worst.price)+
          "，位元出货 "+pct(worst.bits)+"，量价乘积 "+pct(worst.effect)+"。这是季度环比复合近似，未计汇率和成本。"):null,
      a.spans.length?fold("逐段核对连续降价",table(["起止季度","季数","累计均价","累计出货","量价乘积","各季原件"],
        a.spans.map(z=>[z.first+" 至 "+z.last,z.quarters,pct(z.price),pct(z.bits),pct(z.effect),row(...z.citations.map(id=>link(r,id)))]))):null,
      a.quarters.length?fold("核对海力士补录公告 · "+a.quarters.length+" 期",stack(
        sub("缺量或价时不累计。2008 年一季度资料未收齐。2023 年第三季度出货口径未核，不计入位元统计。"),
        table(["季末","出货环比","均价环比","口径","来源"],a.quarters.slice().reverse().map(x=>
          [x.period,rate(x.bits),rate(x.price),x.note||"厂商环比",link(r,x.cite)])))):null,
      a.annual.length?fold("美光年报 · "+a.annual.length+" 期产品量价与库存",stack(
        sub("产品变动为财年同比。合并库存及资本开支单位为百万美元。区间描述不折算成单点，库存为账面金额。2018 财年及以前为 Trade NAND 口径。"),
        table(["财年","口径","均价","出货","收入","单位成本","合并库存","库存同比","购建固定资产","年报","XBRL"],
          a.annual.slice().reverse().map(x=>[x.year,x.scope,rate(x.asp),rate(x.bits),rate(x.revenue),rate(x.cost),fmt(x.inventory),
            pct(x.inventory_yoy),fmt(x.capex),link(r,x.cite),link(r,x.sec)])))):null,
      a.episodes.length?fold("价格传导与反例 · "+a.episodes.length+" 项",table(["公布","区间","性质","观察","核对内容","来源"],
        a.episodes.map(x=>[x.period,x.window,x.context,x.topic,x.observation,link(r,x.cite)]))):null
    ));
  }
  function report(r){
    const c=r.cycle,e=r.elasticity,s=r.scenario||{},x=r.fund.at(-1);
    const heading=panel(r.symbol+" · "+r.product+" · "+r.day, stack(
      row(tag(r.demo?"随版实测资料 · 离线":"个人研究","info"),tag(r.strict?"严格日截点":"事后回看","warn"),bold(r.status)),
      div("lab-facts",card("公开现货快照",pct(c.spot.change),c.spot.period||"缺同规格报价"),
          card("公开合约快照",pct(c.contract.change),c.contract.period||"缺同规格报价"),
          card("月度方向",c.comparison,c.sample_end?"自备资料截至 "+c.sample_end:"各自前一期为基准"),
          card("三大厂合计",x?fmt(x.selected)+"%":"—",x?x.period+" · 基金敞口":"无基金资料")),
      ...r.facts.map(t=>div("",t)), ...r.risks.map(t=>sub(t)),
      sub("本机更新批次 "+(Object.entries(r.updates).map(([a,b])=>a+" / "+b).join(" · ")||"未使用")+"　研究指纹 "+r.fingerprint.slice(0,14))),
      row(btn("导出 Markdown",()=>save("存储研究-"+r.day+".md",r.markdown)),btn("导出 JSON",()=>save("存储研究-"+r.day+".json",JSON.stringify(r,null,2)))));
    const hbm=panel("HBM · 产能与产品结构",stack(
      ...r.hbm.map(t=>row(link(r,t.cite), t.category==="capacity"?"年末投片 / 位元份额估计　"+t.years.map((year,i)=>year+" 年 "+t.wafer[i]+"% / "+t.output[i]+"%").join("　"):
        t.category==="share"?"2026 年第三季度 HBM 营收份额估计　"+Object.entries(t.share).map(([k,n])=>names[k]+" "+n+"%").join("　"):
        "混合均价预测　"+t.year+" 年同比 "+pct(t.change))),
      sub(r.hbm.length?"预测与估算另列。投片份额无法单独解释产出差异，未取得同规格良率。":"当前时点缺少可用 HBM 资料。")));
    const market=panel("终端需求与供给压力",stack(
      div("lab-facts",card("位元需求变化",pct(r.market.demand),"用户情景"),
        card("晶圆有效产出变化",pct(r.market.output),"假设投片、密度与良率"),
        card("可交付变化",pct(r.market.supply),r.market.constrained?"受封装限制":"给定条件下"),
        card("需求减供应",fmt(r.market.gap)+" 个百分点","不等同缺货比例")),
      sub(r.market.caveat),
      table(["需求分项","对总位元变化的贡献（百分点）"],Object.entries(r.market.parts).map(([k,v])=>[({phone:"手机",pc:"电脑",server:"服务器"})[k]||k,fmt(v)])),
      fold("终端出货、配置与产能 · "+r.terminal.length+" 条",stack(
        caution("按资料日期列示。传闻只作待核线索，未应用于计算。预期值会修订，注意区分统计、厂商规格和计划。"),
        table(["期间或预测日","类别","对象","口径","公开线索","核对重点","查证"],r.terminal.map(v=>[v.period,tag(v.label,["传闻","预测"].includes(v.label)?"warn":"info"),v.segment,v.scope,v.text,v.caution,link(r,v.cite)]))),
        r.product==="HBM")));
    const lead=panel("现货走弱后，合约也会下跌吗？",stack(
      div("",c.note), c.lead.length?table(["滞后月","配对数","现货跌","合约跌","持平","上涨","现货跌后合约均变","其余月均变"],
        c.lead.map(v=>[v.lag,v.pairs,v.declines,v.follow,v.flat,v.opposite,pct(v.decline_mean),pct(v.other_mean)])):null,
      sub("下跌、持平和上涨仅统计现货下跌后的配对。相邻日期可能重叠，未满月的快照会变化，缺月不补。"),
      c.lead.some(v=>v.pairs)?fold("查看全部配对月份",table(["滞后月","现货月份","现货变化","合约月份","合约变化"],
        c.lead.flatMap(v=>v.windows.map(w=>[v.lag,w.start,pct(w.spot),w.end,pct(w.contract)])))):null,
      r.prices.length?fold("公开报价 · "+r.prices.length+" 条变化",table(["观察日","规格","对比日","变化","查证"],
        r.prices.slice().reverse().map(t=>[t.period,t.name,t.previous,pct(t.change),link(r,t.cite)]))):null));
    const elasticity=panel("降价后，多卖出的产品够吗？",stack(
      div("lab-facts",card("历史降价季度",e.count,"海力士 2015–2020"),
        card("量价齐跌",e.both_down,"本季出货同步下降"),
        card("出货足以抵消降价",e.offset,"按量价相乘估算"),card("量价联动中位数",fmt(e.median),"对数变化比")),
      sub("企业季度数据受行业需求、季节、份额与产品结构共同影响，不能当作因果弹性。卖方估算仅供交叉检查。"),
      r.history.length?fold("海力士公告与机构估算",table(["季度","类别","位元环比","均价环比","量价推算","查证"],
          r.history.slice().reverse().map(t=>[t.period,t.measured?"公司披露":"研究估计",pct(t.bits),pct(t.price),
            pct((1+t.bits/100)*(100+t.price)-100),link(r,t.cite)]))):null));
    const fund=panel("DRAM.US · 基金敞口",x?stack(
      row(link(r,x.cite),bold(x.period),sub("权重来自表内日期，当期共 "+x.count+" 条。直接持有与存托凭证合并。")),
      x.stale?caution("该历史持仓表已相隔 "+x.age+" 天。仅作历史演练。"):null,
      x.affected!=null?div("note","冲击对象净敞口 "+fmt(x.affected)+"%，占映射绝对敞口 "+pct(x.coverage)+"，估算贡献 "+fmt(x.contribution)+" 个百分点。"):null,
      x.unmatched.length?caution("未匹配当期映射 "+x.unmatched.join("、")):null,
      table(["对象","直接及存托 %","互换 %","合计 %","自设冲击","贡献（百分点）"],Object.entries(x.components).sort((a,b)=>b[1].combined-a[1].combined)
        .map(([k,a])=>[names[k]||k,fmt(a.direct),fmt(a.swap),fmt(a.combined),pct(r.stress?.[k]),r.stress?.[k]!=null?fmt(r.stress[k]*a.combined/100):"—"])),
      sub("净敞口可超过 100%。冲击覆盖按已映射发行人净权重的绝对值计算，不代表基金净资产覆盖率。未填部分不估计。"),
      fold("逐期调仓对照",table(["日期","海力士 %","美光 %","三星 %","已识别 %","查证"],
        r.fund.slice().reverse().map(t=>[t.period,...["000660.KS","MU.US","005930.KS"].map(k=>fmt(t.components[k]?.combined)),fmt(t.mapped),link(r,t.cite)])))):
      sub("缺相应时点的基金资料。"));
    const companies=panel("三大厂商 · 经营与投入",stack(...Object.entries(r.company).map(([code,t])=>{
      const mu=code==="MU.US",sk=code==="000660.KS";
      const headers=mu?["财季","DRAM","NAND","其他","查证"]:sk?["季度","合并营收","营业利润","查证"]:["季度","存储收入","合并库存","查证"];
      return fold(names[code]+" · "+(mu?"百万美元":"十亿韩元"),stack(
        t.detail.length?table(headers,t.detail.slice().reverse().map(v=>[v.period,...(mu?[v.DRAM,v.NAND,v.other]:sk?[v.revenue,v.operating]:[v.memory,v.inventory]).map(a=>fmt(a)),link(r,v.cite)])):sub("暂无相应公司或业务披露"),
        mu?fold("美光产品收入变化原因",stack(
          sub("10-K 说明全年同比，10-Q 说明当季环比。定性范围沿用原文含义，不能精确代替数量。"),
          table(["截止日","口径","DRAM 均价","DRAM 位元","NAND 均价","NAND 位元","查证"],t.detail.slice().reverse().map(a=>[a.period,a.drivers.basis,...a.drivers.DRAM,...a.drivers.NAND,link(r,a.cite)])))):null,
        sub("库存为合并账面金额，资本开支按支出额列示。美光使用实际财季，韩国厂商的行情服务没有可核首发日。"),
        t.rows.length?table(["期末","合并库存","库存环比","资本开支","开支环比","毛利","查证"],t.rows.slice().reverse().map(v=>[v.period,fmt(v.inventory),pct(v.changes.inventory),fmt(v.capex),pct(v.changes.capex),fmt(v.gross),link(r,v.cite)])):sub("无可核投入数据"),
        btn("在一键研究中核对行情",()=>go("lab",{q:code,day:r.day}))),code===r.symbol);
    })));
    const custom=r.auxiliary.length?panel("同规格自备资料 · "+c.phase,stack(
      c.stale?caution("资料过期，"+c.sample_end+" 历史阶段为「"+c.historical_phase+"」，不能推断当前阶段。"):null,
      sub(r.auxiliary[0].product+" · "+r.auxiliary[0].sku+" · "+r.auxiliary[0].unit+" · "+r.auxiliary[0].binding),
      sub("按月计算。降价期 "+r.user_elasticity.count+" 个，出货抵消降价 "+r.user_elasticity.offset+" 次。"),
      table(["月份","现货","合约","出货","库存","产能","良率 %","发布日"],
        r.auxiliary.slice().reverse().map(v=>[v.period,...["spot","contract","bits","stock","capacity","yield_pct"].map(k=>fmt(v[k])),v.published])))):null;
    const scenario=panel("产品冲击 · 自设情景",stack(
       div("lab-facts",card("出货变化",pct(s.bits),"终端 × 搭载量 × 份额"),card("保收入所需",pct(s.required_bits),"出货变化"),
          card("保毛利额所需",pct(s.required_profit_bits),"单位贡献为负时暂停"),card("收入变化",pct(s.sales_change),"含未受冲击业务")),
       div("","毛利额 "+fmt(s.gross)+"　税前利润 "+fmt(s.profit)+"　每股收益 "+fmt(s.eps)+"　假设每股价值 "+fmt(s.implied)),
       sub(s.caveat)));
    const evidence=panel("资料溯源",fold("逐项原件、首发与采集时间 · "+r.sources.length+" 项",
      table(["原件","资料源","资料日","发布日","采集日 UTC","摘要前 12 位"],r.sources.map((v,i)=>[link(r,i+1),v.title,v.period,v.published||"待核",v.collected.slice(0,10),v.sha256.slice(0,12)]))));
    const etf=r.symbol==="DRAM.US";
    return stack(heading,etf?fund:null,custom,market,r.product==="HBM"?hbm:null,r.product!=="HBM"||r.auxiliary.length?lead:null,
      historyPanel(r),r.product!=="HBM"?elasticity:null,!etf?scenario:null,companies,!etf?fund:null,r.product!=="HBM"?hbm:null,evidence);
  }
  register("memory215",async ctx=>{
    const raw=String(ctx.params.q||"").toUpperCase(), initial=({"000660":"000660.KS","005930":"005930.KS","MU":"MU.US"})[raw]||raw;
    const q=select([...Object.entries(names),["sector","仅研究产品"]],initial in names?initial:products.includes(initial)?"sector":"DRAM.US");
    const product=select(products,products.includes(initial)?initial:products.includes(ctx.params.product)?ctx.params.product:"DRAM");
    const day=input(ctx.params.day||(ctx.demo?"2026-12-16":new Date().toISOString().slice(0,10)),{type:"date"});
    const strict=input("",{type:"checkbox",checked:ctx.params.strict===true||ctx.params.strict==="1"}),csv=input("",{type:"file",accept:".csv,text/csv"});
    const controls={},status=sub(""),options=stack(),out=stack();
    function numberField(target,k,label,v){
      const n=input(v,{type:"number",step:"any"});
      target[k]=n;
      return field(label,n);
    }
    const pressure=stack();
    let assumptions={};
    function selectPressure(){
      assumptions={};
      const base=[["wafer","总投片变化 %",0],["productivity","每片理论位元变化 %",0],["pass_before","原良率 %（示例）",80],["pass_after","新良率 %（示例）",80]];
      const split=[["before","原 HBM 占 DRAM 投片 %",20],["after","新 HBM 占 DRAM 投片 %",20]];
      const hbm=[["server_units","AI 服务器数量变化 %",0],["gpu_before","原每机 GPU 数",8],["gpu_after","新每机 GPU 数",8],
        ["memory_before","原每卡 HBM（GB）",180],["memory_after","新每卡 HBM（GB）",180],["assembly","封装有效产出变化 %",0]];
      const mass=[["server_share","原服务器位元份额 %",50],["phone_share","原手机位元份额 %",25],
        ["server_units","服务器出货变化 %",0],["server_bits","每台服务器容量变化 %",0],
        ["phone_units","手机出货变化 %",0],["phone_bits","每部手机容量变化 %",0],["pc_units","PC 出货变化 %",0],["pc_bits","每台 PC 容量变化 %",0]];
      const controls=[...(product.value==="HBM"?hbm:mass),...base,...(product.value==="NAND"?[]:split)];
      pressure.replaceChildren(fold("终端需求、投片与良率情景",stack(
         sub(product.value==="HBM"?"仅演练 GPU 服务器。假设基期晶圆有效输出与封装产能匹配。":"假设基期位元需求只来自服务器、手机和电脑，剩余份额归电脑。普通 DRAM 不含 HBM。"),
         caution("所有预填值只用于演练。请按相同期间、相同品类输入。切换产品会重置本组假设。"),
         grid(...controls.map(([k,label,v])=>numberField(assumptions,k,label,v))))));
    }
    product.onchange=()=>{
      if(csv.files.length){
        csv.value="";
        status.textContent="已切换产品，已移除原有文件，请按新品类重新选择。";
      }
      selectPressure();
    };
    selectPressure();
    const model=fold("自设情景 · 量价与盈利",stack(
       caution("预填为虚构公司，单位自定。金额和股数应取同一数量级。此处不自动复制真实数据。"),
       grid(...[["price","产品均价变化 %",-20],["devices","终端销量变化 %",0],["density","单机搭载变化 %",25],
        ["share","公司份额相对变化 %",0],["exposure","受影响收入占比 %",100],["anchor","原收入",100],
        ["variable","原变动成本占收入 %",50],["fixed","固定开支占原收入 %",10],["cost_delta","单位成本变化 %",-10],
        ["tax","所得税率 %",25],["shares","原股数",10],["dilution","股数变化 %",0],["multiple","原市盈率",12],
        ["multiple_delta","市盈率变化 %",0]].map(([k,s,v])=>numberField(controls,k,s,v))),
       row(...[-20,-50,-70,-80].map(v=>btn("降价 "+(-v)+"%",()=>{controls.price.value=v;return run()})))));
    let changes={},shockId="";
    const shockFields=stack(),shock=fold("基金压力 · 自设成分股涨跌幅",shockFields);
    function resetShock(){
      changes={};shockId="";
      shockFields.replaceChildren(sub("请先按资料日重新核对，以载入当期可见的映射成分。"));
    }
    function renderShock(r){
      const last=r.fund.at(-1);
      if(!last){
        resetShock();
        shockFields.replaceChildren(sub("当前资料日及截点没有可用的基金持仓。"));
        return;
      }
      const id=r.sources[last.cite-1].sha256;
      if(shockId===id)return;
      changes={};shockId=id;
      const keys=Object.keys(last.components).sort((a,b)=>last.components[b].combined-last.components[a].combined);
      shockFields.replaceChildren(
        sub(last.period+" · "+keys.length+" 个映射对象。按股票输入涨跌幅，变化为零填 0，留空不估计。"),
        grid(...keys.map(k=>numberField(changes,k,(names[k]||k)+" %",""))),
        btn("全部填入 −20%",()=>{
          Object.values(changes).forEach(n=>{n.value="-20"});
          return run();
        }));
    }
    resetShock();
    day.addEventListener("input",resetShock);
    strict.addEventListener("change",resetShock);
    function optionsFor(){
      options.replaceChildren(q.value==="DRAM.US"?shock:model);out.replaceChildren();
    }
    q.onchange=optionsFor;optionsFor();
    const sample=fold("自备月度资料 · 只在本次报告使用",stack(field("同一产品规格 CSV",csv),
      sub("每行填写 product（DRAM、NAND 或 HBM）和规格。每月一行，良率填百分数。超过 62 天的月报仅作历史核对。"),
      row(btn("下载模板",()=>save("存储月度资料.csv",template)),btn("移除文件",()=>{csv.value="";out.replaceChildren()}))));
    let seq=0;
    async function run(){
      const n=++seq;
      const body={q:q.value==="sector"?product.value:q.value,day:day.value,product:product.value,strict:strict.checked};
      if(Object.values(assumptions).some(c=>!c.value.trim()))throw Error("请补齐供需情景，变化为零请填 0。");
      body.market=Object.fromEntries(Object.entries(assumptions).map(([k,v])=>[k,v.value]));
      if(q.value==="DRAM.US"){
        body.stress=Object.fromEntries(Object.entries(changes).filter(([,v])=>v.value.trim()).map(([k,v])=>[k,v.value]));
      }else{
        if(Object.values(controls).some(v=>!v.value.trim()))throw Error("请补齐自设情景，变化为零请填 0。");
        body.inputs=Object.fromEntries(Object.entries(controls).map(([k,v])=>[k,v.value]));
      }
      out.replaceChildren();
      status.textContent="正在按日期核对…";
      try{
        if(!ctx.demo&&csv.files[0]){
          if(csv.files[0].size>200000)throw Error("CSV 文件超过 200 KB。");
          body.custom=await csv.files[0].text();
        }
        const r=await api("memory215.report",body);
        if(n===seq){
          renderShock(r);
          out.replaceChildren(report(r));
          status.textContent=r.day+" · 已核对";
        }
      }catch(e){status.textContent="核对失败，请检查输入";throw e}
    }
    const notice=div("sub");
    const sync=btn("更新存储资料",async()=>{
      if(!await confirm("从公开来源更新存储资料","只请求 raw.githubusercontent.com、data.sec.gov、query1.finance.yahoo.com、www.idc.com 与 www.roundhillinvestments.com 上预设的存储行情、公司及基金文件。原件保存在本机，每个 UTC 日可执行一轮。","确认更新"))return;
      sync.disabled=true;
      try{
        notice.textContent="正在取数。某一来源失效时保留以前的批次。";
        const result=await api("memory215.refresh",{confirmed:true});
        notice.textContent="更新批次 "+result.batch+" · 新增 "+result.updated.length+" 组　"+result.warnings.join("　");
        resetShock();
        await run();
      }finally{sync.disabled=false}
    });
    const form=panel("存储产业研究",stack(
      sub("选择产品，查看价格传导与历史量价，再核对三大厂商和基金。演示使用真实公开资料及虚构压力假设。"),
      grid(field("研究对象",q),field("存储产品",product),field("资料日",day)),
      field("严格日截点",strict,"首发日和采集日均早于资料日。资料不足时保留未知。"),
      pressure,options,ctx.demo?null:sample,
      row(btn("重新核对",run,"primary"),ctx.demo?null:sync,status),notice));
    form.addEventListener("input",()=>{seq++;out.replaceChildren();status.textContent="输入已变更，请重新核对"});
    await run();
    return div("lab stack",form,out);
  });
})();
