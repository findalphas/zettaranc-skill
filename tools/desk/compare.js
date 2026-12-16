(() => {
  "use strict";
  const {h,register,btn,input,field,select,panel,row,div,stack,tag,plain,fmt,icon}=window.Desk;
  const {sub,bold,details,short,time,listing,downloads,queryPage}=window.Desk.reportTools;
  const stance={support:"支持",oppose:"反对",neutral:"中性",insufficient:"证据不足"};
  const tones={support:"good",oppose:"bad",neutral:"info",insufficient:"warn"};
  const relations={conflict:"分歧",agree:"同向",unresolved:"待核",missing:"缺项"};
  const axes={z:"Z 哥",growth:"成长",cycle:"周期",supply:"供需",momentum:"动量",reversion:"回归",event:"事件"};
  const types={identity:"证券身份",bar:"日线",calendar:"交易日历",action:"公司行动",statement:"财报",
    estimate:"业绩预测",supply:"供需",commitment:"供应承诺",event:"事件",expectation:"事前预期",
    universe:"样本池",tape:"资金筹码",financial:"财务数据"};
  const badge=c=>tag(stance[c.stance],tones[c.stance]);
  const family=c=>c.family==="proxy"?"Z 哥体系 · 项目代理":"外部方法";
  function percent(x) {
    if(x==null) return "—";
    const n=x*100;
    return (n!==0&&Math.abs(n)<0.01?n.toPrecision(3):fmt(n))+"%";
  }
  const fact=(label,value,hint)=>div("cp-fact",sub(label),bold(value),sub(hint));
  const lines=xs=>h("ul",null,xs.map(x=>h("li",null,x)));
  const title=(r,key)=>r.cards.find(c=>c.key===key).name;
  const pick=(r,id,choice,label)=>select(r.cards.map(c=>[c.key,c.name]),choice,
    {id:"compare-"+id,"aria-label":label});
  const block=(label,body)=>div("cp-block",bold(label),div("",body));
  const matrixName=(r,p)=>title(r,p.left)+" 与 "+title(r,p.right);
  const findPair=(r,a,b)=>r.pairs.find(p=>p.left===a&&p.right===b||p.left===b&&p.right===a);

  function query(demo,{q,day,at,calculate}) {
    const etf=(id,code,required)=>input(demo?code:"",{id:"compare-"+id,
      maxLength:100,autocomplete:"off",required,placeholder:"同市场 ETF"});
    const number=(id,value,min,max,step=1)=>input(value,{type:"number",id:"compare-"+id,min,max,step,required:true});
    const benchmark=etf("benchmark","900099.SH",true),sector=etf("sector","900098.SH",false);
    const product=select(["DRAM","NAND","HBM","未指定"],"DRAM",{id:"compare-product"});
    const cost=number("cost",25,0,1000),budget=number("budget",100,1,10000),stress=number("stress",8,0,100,"any");
    stress.oninput=()=>stress.setCustomValidity(stress.value!==""&&stress.valueAsNumber<=0?"压力跌幅须大于零。":"");
    q.maxLength=100;
    return {form:div("cp-form",
      field("目标股票",q),field("市场基准",benchmark),field("行业参照 · 可选",sector),field("产品",product),
      field("资料日 · 交易所当地",day),field("可用截止 · 北京时间",at),
      field("往返成本 · 基点",cost),field("风险预算 · 基点",budget),field("压力跌幅 · %",stress),calculate),
      controls:{benchmark,sector,product,cost_bps:cost,budget_bps:budget,stress_pct:stress}};
  }

  function matrix(r,open) {
    const cells=[sub("方法"),...r.cards.map(c=>bold(axes[c.key]))];
    r.cards.forEach((a,i)=>{
      cells.push(bold(axes[a.key]));
      r.cards.forEach((b,j)=>{
        if(i===j) {cells.push(plain("—","cp-diagonal"));return}
        const p=findPair(r,a.key,b.key),label=relations[p.relation];
        const name=matrixName(r,p)+" · "+label+" · 共同证据 "+p.shared+" 条";
        if(i<j) {
          const cell=btn(label,()=>open(1,p),"cp-cell cp-"+p.relation);
          cell.title=name;
          cell.setAttribute("aria-label",name);
          cells.push(cell);
        } else {
          const count=plain(p.shared,"cp-shared");
          count.title=name;
          count.setAttribute("aria-label",name);
          cells.push(count);
        }
      });
    });
    const grid=div("cp-matrix",cells);
    grid.tabIndex=0;
    grid.setAttribute("role","group");
    grid.setAttribute("aria-label","上三角为可选关系，下三角为共同证据条数");
    return panel("分歧矩阵",[
      sub("点击右上半区的关系，查看两种方法如何得出判断。左下数字为共同引用的证据条数。"),
      grid,div("row cp-legend",Object.entries(relations).map(([k,v])=>plain(v+" "+r.pairs.filter(p=>p.relation===k).length,"tag cp-"+k))),
      div("note",r.conflicts.length?
        [bold("先核对一处分歧"),h("p",null,matrixName(r,r.conflicts[0])+"。"+r.conflicts[0].check),
          btn("查看这对分歧",()=>open(1,r.conflicts[0]),"text")]:
        "当前截面未出现直接对立。方向相同也可能来自同一批材料，不代表各自独立验证。"),
      sub("同向仅指当前方向一致。研究期限、适用条件和反证仍须单独核查。")
    ],tag(r.conflicts.length+" / "+r.pairs.length+" 对有分歧",r.conflicts.length?"warn":""));
  }

  function overview(r,open) {
    function card(c) {
      const b=btn([div("cp-name",bold(c.name),badge(c)),
        div("cp-summary",c.summary),icon("right",15)],()=>open(2,c),"cp-method");
      b.setAttribute("aria-label","查看"+c.name+"详情");
      return b;
    }
    const partition=(family,label)=>div("cp-group",
      div("cp-family",label),r.cards.filter(c=>c.family===family).map(card));
    const p=r.performance;
    return stack(panel("同一比较口径",[
      div("cp-stats",
        fact("回看 20 日净超额",percent(p.excess),"收盘至收盘 · 标的扣费 / "+r.benchmark.symbol+" 毛收益"),
        fact("20 日最大回撤",percent(p.drawdown),"已核实 "+p.n+" 段"),
        fact("往返成本",r.cost_bps+" 基点","净值风险预算 "+r.budget_bps+" 基点"),
        fact("模拟暴露上限",percent(r.risk.ceiling),"压力跌幅 "+r.stress_pct+"% · 仅作测算")),
      p.reason?div("note caution",p.reason):null
    ],btn("核对计算口径",()=>open(3),"small")),
      div("cp-columns",panel("七种视角",[
        sub("支持或反对表示该方法对标的当前偏强假设的态度。不同期限分别阅读，不作投票或排名。"),
        div("cp-methods",partition("proxy","Z 哥体系 · 项目量化代理"),
          partition("external","外部研究方法 · 不归为讲者规则")),
        sub("选中任一方法，核对适用环境、反证、失效条件与原始材料。")
      ],div("row cp-legend",Object.keys(stance).map(k=>tag(stance[k]+" "+r.counts[k],tones[k])))),
      matrix(r,open)));
  }

  function methodPanel(c,open) {
    const refs=btn("追溯证据 · "+c.refs.length,()=>open(4,[c]),"small");
    refs.setAttribute("aria-label","追溯证据 · "+c.name);
    return panel(c.name,[
      row(tag(family(c),c.family==="proxy"?"good":"info"),sub(c.horizon)),
      div("note",bold(c.summary)),
      block("适用环境",c.suitable),
      block("方法与条件",c.method),
      block("判断依据",c.facts.length?lines(c.facts):"当前截面缺少可用依据。"),
      div("cp-counter",block("反面证据",c.counter.length?lines(c.counter):"未见已核实反证，仍须核查遗漏。"),
        block("失效与复核",c.invalidation)),
      c.metrics&&Object.keys(c.metrics).length?details("核对计算字段",h("pre",null,JSON.stringify(c.metrics,null,2))):null,
      div("row between",refs,sub("共同口径 ",short(c.envelope_hash)))
    ],badge(c));
  }

  function pairView(r,pair,open) {
    const p=pair||r.conflicts[0]||r.pairs[0];
    const left=pick(r,"left",p.left,"左侧方法"),right=pick(r,"right",p.right,"右侧方法");
    const host=div("stack");
    const choices=select(r.pairs.map((pair,i)=>[String(i),relations[pair.relation]+" · "+matrixName(r,pair)]),
      String(r.pairs.indexOf(p)),{"aria-label":"切换比较组合",id:"compare-pair"});
    function update() {
      const pair=findPair(r,left.value,right.value);
      const selected=[left,right].map(c=>r.cards.find(x=>x.key===c.value));
      for(const [a,b] of [[left,right],[right,left]])
        for(const o of a.options) o.disabled=o.value===b.value;
      choices.value=String(r.pairs.indexOf(pair));
      const shared=btn("共同证据 · "+pair.shared,()=>open(4,selected),"small");
      shared.disabled=!pair.shared;
      host.replaceChildren(
        div("note cp-argument",row(plain(relations[pair.relation],"tag cp-"+pair.relation),bold(pair.reason)),
          h("p",null,"下一步核对　"+pair.check),row(shared,sub("共同引用只计一次。相同方向不等于独立印证。"))),
        div("grid2",selected.map(c=>methodPanel(c,open))));
    }
    left.onchange=right.onchange=update;
    choices.onchange=()=>{
      const pair=r.pairs[+choices.value];
      left.value=pair.left;right.value=pair.right;update();
    };
    update();
    return stack(panel("逐项对照",div("cp-select",field("左侧方法",left),field("右侧方法",right),field("全部组合",choices)),
      sub("仅改变查看组合，不会重算或改写报告。")),host);
  }

  function methodView(r,active,open) {
    const method=pick(r,"method",active?.key||r.cards[0].key,"查看方法"),body=div("stack");
    function draw() {
      const card=r.cards.find(c=>c.key===method.value);
      const pairs=r.pairs.filter(p=>p.left===card.key||p.right===card.key);
      body.replaceChildren(div("cp-columns",methodPanel(card,open),
        panel("与其他方法的关系",[
          div("cp-others",pairs.map(p=>{
            const other=r.cards.find(c=>c.key===(card.key===p.left?p.right:p.left));
            return btn([div("row between",bold(other.name),plain(relations[p.relation],"tag cp-"+p.relation)),
              sub(p.reason),sub("共同证据 "+p.shared+" 条")],()=>open(1,p),"cp-peer");
          })),
          sub("选择一组关系，核查双方证据和下一步验证条件。")
        ])));
    }
    method.onchange=draw;
    draw();
    return stack(div("row between",field("查看方法",method),sub("每个视角保留原有依据，不汇总为单一分数。")),body);
  }

  function common(r) {
    const p=r.performance,x=r.risk;
    return stack(
      panel("统一数据截面",[
        div("cp-stats",fact("目标股票",r.identity.symbol,r.identity.name),
          fact("同市场基准",r.benchmark.symbol,r.benchmark.name),
          fact("行业参照",r.sector?.symbol||"未指定",r.sector?.name||"留缺不补"),
          fact("供需品种",r.product,"限同规格可比数据")),
        row(tag(r.day),sub(r.strict?"严格采集":"按可用时间"," · 截止北京 ",time(r.at)),
          sub("整批入库 ",r.imported?time(r.imported):"内置模板"," · 入库截止 ",r.vintage?time(r.vintage):"未限")),
        row(sub("市场与币种 ",r.identity.market," · ",r.identity.currency),
          sub("日历 ",r.calendar.version,"　",short(r.calendar.sha256)),
          sub("基线规则 ",r.baseline.version,"　",short(r.baseline.sha256))),
        sub("共同口径 SHA-256　",h("code",null,r.envelope_hash))
      ]),
      div("grid2",
        panel("过去 20 个交易日",[
          sub("历史表现按复权收盘价对照同期基准毛收益。各视角共用，不能据此推算各策略的独立收益。"),
          div("cp-grid",fact("标的毛收益",percent(p.gross),"尚未扣费"),fact("同期基准",percent(p.benchmark),r.benchmark.symbol),
            fact("标的净收益",percent(p.net),"扣除一次往返成本"),fact("净超额",percent(p.excess),"标的净收益减基准")),
          row(sub("区间 ",p.start||"未核实"," 至 ",p.end||"未核实"),sub("最大回撤 ",percent(p.drawdown))),
          p.reason?div("note caution",p.reason):null
        ],tag("已核实 "+p.n+" 段")),
        panel("压力假设与风险预算",[
          sub("1 个基点等于 0.01%。上限按给定预算和单次压力损失估算，实际损失可能超过假设。"),
          div("cp-grid",fact("统一往返成本",percent(x.cost),r.cost_bps+" 基点"),
            fact("净值风险预算",percent(x.budget),r.budget_bps+" 基点"),
            fact("标的压力跌幅",percent(x.stress),"情景输入"),fact("含费压力损失",percent(x.loss),"跌幅加往返成本")),
          div("note",row(bold("模拟暴露上限"),bold(percent(x.ceiling))),
            "净值风险预算除以含费压力损失，最高 100%。按此上限测算，压力损失占净值 "+percent(x.at_ceiling)+"。仅供压力测试，不构成仓位建议。")
        ])),
      panel("逐项核对",[
        listing(["方法","归属","研究期限","适用环境","口径指纹"],r.cards,
          c=>[c.name,family(c),c.horizon,c.suitable,short(c.envelope_hash)]),
        lines(r.summary)
      ]));
  }

  function evidence(r,verifier,scope,open) {
    const sets=(scope||[]).map(c=>new Set(c.refs));
    const evidence=r.evidence.filter(e=>sets.every(set=>set.has(e.sha256))).reverse();
    const filter=select([["","全部类型"],...[...new Set(evidence.map(e=>e.kind))].map(k=>[k,types[k]||k])],"",
      {"aria-label":"按证据类型筛选"});
    const matches=div("stack");
    function draw() {
      const records=evidence.filter(e=>!filter.value||filter.value===e.kind);
      matches.replaceChildren(sub("当前显示 "+records.length+" 条，完整报告含 "+r.evidence.length+" 条。",
        "预测的归属日期可以晚于资料日。核对可见性时，请看可用与采集时间。"),
        listing(["证券编号","类型","归属日期","可用 · 北京","采集 · 北京","来源与授权","记录与指纹"],records,
          e=>[e.id,types[e.kind]||e.kind,e.date,time(e.known),time(e.collected),[e.source,sub(e.license||"未注明")],
            details("第 "+e.version+" 版",short(e.sha256),h("pre",null,JSON.stringify(e,null,2)))],
          "当前没有可核对的记录。未提供的资料不参与判断。"));
    }
    filter.onchange=draw;
    draw();
    const source=panel(scope?scope.map(c=>c.name).join(" 与 ")+(sets.length===2?" · 共同证据":" · 所引证据"):"可见原始证据",
      matches,[filter,scope?btn("查看全部证据",()=>open(4),"small"):null]);
    const file=panel("完整报告与复核",[
      row(tag("V"+r.version),bold(r.identity.symbol),sub("资料日 "+r.day+"　截止北京 "+time(r.at))),
      div("grid3",[["资料批次",r.revision],["证据指纹",r.evidence_hash],["计算结果",r.fingerprint]].map(([label,value])=>
        div("",sub(label),h("code",null,value)))),
      downloads("compare",r.identity.id,r,verifier),
      sub("筛选仅影响显示。导出包含全部七种视角、对照与可见证据。个人资料请保存在本机。"),
      details("阅读中文报告",h("pre",null,r.markdown))
    ]);
    const reading=panel("Z 哥体系 · 纪要对照",r.reading.length?[
      sub("原段只供核对体系与反例。六种外部方法不归入讲者规则。"),
      div("grid2",r.reading.map(n=>h("a",{href:"/reader/pages/"+n.note+".html#"+n.anchor,
        target:"_blank",rel:"noopener"},n.note+" · "+n.anchor+"　"+n.topic+" ↗")))
    ]:sub("此截点或严格模式下未列出可查纪要。"));
    return stack(scope?source:file,reading,scope?file:source);
  }

  function report(r,verifier) {
    const tabs=div("tabs"),body=div("stack");
    const views=[
      ["七视角总览",()=>overview(r,open)],
      ["两两对照",p=>pairView(r,p,open)],
      ["视角详解",c=>methodView(r,c,open)],
      ["共同口径",()=>common(r)],
      ["证据与导出",scope=>evidence(r,verifier,scope,open)]
    ];
    const buttons=views.map(([title],i)=>btn(title,()=>open(i)));
    tabs.append(...buttons);
    function open(i,arg) {
      buttons.forEach((b,j)=>{b.classList.toggle("active",i===j);b.setAttribute("aria-pressed",String(i===j))});
      body.replaceChildren(views[i][1](arg));
      if(tabs.isConnected&&!tabs.contains(document.activeElement)) {
        buttons[i].focus({preventScroll:true});
        if(tabs.getBoundingClientRect().top<0) tabs.scrollIntoView({block:"start"});
      }
    }
    open(0);
    return stack(!r.demo&&r.evidence.some(x=>/模拟|虚构/.test(x.source))?
      div("note caution","当前批次包含模拟材料，仅供教学核对。"):null,
      div("row between",tabs,row(bold(r.identity.symbol),plain(r.identity.name),tag(r.day),
        sub(r.strict?"严格采集":"按可用时刻"," · 北京 ",time(r.at)))),
      body,r.warnings.length?div("note caution",details("限制与待核事项 · "+r.warnings.length,lines(r.warnings))):null,
      sub("共同口径 ",short(r.envelope_hash),"　数据批次 ",short(r.revision),"　各视角独立保留，未生成综合分数或交易指令。"));
  }

  register("compare",ctx=>queryPage(ctx,{
    kind:"compare",label:"多策略比较",example:"900091.SH",queryLabel:"目标股票",dayLabel:"资料日",action:"重算比较",
    title:"按同一截面对照七种研究方法",
    guide:"下载模板，准备标的和同市场 ETF 身份、日线、财报、预测、供需与事件。只导入有权使用的资料，缺项保留。",
    presets:[["披露前","12","16:00"],["最新截面","12","23:00"],["严格采集","12","23:00",true],["B1 样例","12","23:00",false,"900092.SH"]],
    query:controls=>query(ctx.demo,controls)
  },report));
})();
