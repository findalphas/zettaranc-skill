(() => {
  "use strict";
  const {api,h,btn,field,input,table,panel,tag,fmt,pct,row,div,stack,plain,register}=Desk;
  const text=(...s)=>div("sub",...s);
  const warn=(...s)=>div("note caution",...s);
  const fold=(title,body,open=false)=>h("details",{class:"lab-fold",open},h("summary",null,title),body);
  const call=(name,obj={})=>api("blind216."+name,obj);
  function download(name,value) {
    const html=typeof value==="string";
    const url=URL.createObjectURL(new Blob([html?value:JSON.stringify(value,null,2)],
      {type:html?"text/html;charset=utf-8":"application/json;charset=utf-8"}));
    h("a",{href:url,download:name}).click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  const label=k=>k==="program"?"程序":k;
  const picker=multi=>input("",{type:"file",accept:".json",multiple:multi});
  async function read(files){
    if(files.some(f=>f.size>100000))throw Error("单份答卷最多 100 KB。请选择匿名 JSON 文件。");
    return Promise.all(files.map(f=>f.text()));
  }
  function issue(trial){
    const target=stack();
    const make=btn(trial?"生成一份试用表":"生成两份独立任务",async()=>{
      const batch=await call("pack",{kind:trial?"trial":"research"});
      target.replaceChildren(row(tag("批次 "+batch.batch.slice(0,8)),tag(batch.count+" 项"),
        batch.files.map(f=>btn(trial?"下载离线试用表":"下载 "+f.slot+" 卷",()=>download(f.name,f.html)))),
        text(trial?"每人请重新生成一份，避免重复计入。":"分别保存 A、B 两份。只发送对应的 HTML 文件，勿附揭晓结果。"));
    },"primary");
    return stack(row(make),target);
  }
  function result(d){
    const ratings=d.comparisons;
    const cells=r=>[r.kind,r.axis,label(r.left)+" / "+label(r.right),r.same+" / "+r.n,pct(r.rate),r.kappa==null?"无定义":fmt(r.kappa,3)];
    const side=(name,x)=>[name,x.signal,x.status,x.view,x.why||"—",x.counter||"—"];
    const item=x=>{
      const info=x.question;
      const pos=[side("A",x.A),side("B",x.B)];
      if(x.program)pos.push(side("程序",x.program));
      return fold(x.number+" · "+x.source+" · "+(x.diff.length?"两人分歧在"+x.diff.join("、"):"两人各项一致"),stack(
        text(info.text),
        info.rows?table(["交易日","开","高","低","收","涨幅 %","量比昨天","量比前五","J"],info.rows):null,
        table(["标注","新增","前序","态度","主要依据","最需复核"],pos),
        h("p",null,x.explanation),text(x.after),text(x.path),x.extra?text(x.extra):null));
    };
    const sub=ratings.filter(x=>x.kind==="行情截面"&&x.left==="A"&&x.right==="B");
    const disputed=d.results.filter(x=>x.diff.length).length;
    return panel("判读对照 · "+d.batch.slice(0,8),stack(
      row(tag("两份独立答卷"),tag("含依据或反证分歧 "+disputed+" / "+d.results.length),
        btn("导出完整复核 JSON",()=>download("review-"+d.batch.slice(0,8)+".json",d))),
      row(sub.map(r=>tag("行情 · "+r.axis+"一致 "+r.same+" / "+r.n))),
      text("行情按程序基线比较。纪要情景仅统计两位研究者之间的一致程度。信息不足是有效选项，分母保留。"),
      table(["材料","判读项目","比较双方","一致题数","一致率","Cohen κ"],ratings.map(cells)),
      text("κ 已扣除按标签占比推算的偶然一致。两人都只选同一类时 κ 无定义。样本是有意选择的练习，不宜推断胜率或推广到全部证券。"),
      fold("逐项混淆计数",table(["材料","项目","比较双方","左方选择","右方选择","题数"],
        ratings.flatMap(r=>r.matrix.map(x=>[r.kind,r.axis,label(r.left)+" / "+label(r.right),x.left,x.right,x.count])))),
      h("h3",null,"逐题查看依据与后续"),
      text("按两人分歧优先排列。程序观察口径为失效或危险时否决，环境未知时信息不足，无新增或市场防守时等待，其他新增时关注。纪要摘录指向整理稿，程序输出不能代表讲者原判。"),
      text("行情来自随版腾讯前复权历史样本。后五日只对照收盘变动和信号演变，未扣成本。原始路径相对于解压后的项目根目录。"),
      [...d.results].sort((a,b)=>b.diff.length-a.diff.length||a.number-b.number).map(item),
      text("A 卷校验值 "+d.receipts.A),text("B 卷校验值 "+d.receipts.B)));
  }
  function trialReport(d){
    const counts=x=>Object.entries(x).map(([k,v])=>k+" "+v).join("、");
    return panel("试用记录 · "+d.count+" 份",stack(
      warn("数据为匿名自报。每份按任务统计，不能证明独立身份或代替操作录像、程序验证和第三方审计。"),
      table(["任务","尝试 / 总数","独立完成 / 尝试","完成情况","用时","卡点","能说明的限制","修改设置"],
        d.stats.map(x=>[x.task,x.attempts+" / "+d.count,x.attempts?x.independent+" / "+x.attempts:"未尝试",
          ...["outcome","time","barrier","evidence","config"].map(k=>counts(x.counts[k]))])),
      row(btn("下载试用汇总 JSON",()=>download("blind-trials.json",d)))));
  }
  register("blind216",async ctx=>{
    const info=await call("info");
    const a=picker(false),b=picker(false),trials=picker(true);
    const reviews=stack(),stats=stack();
    a.onchange=b.onchange=()=>reviews.replaceChildren();
    trials.onchange=()=>stats.replaceChildren();
    const reveal=btn("核对双份答卷并揭晓",async()=>{
      if(!a.files.length||!b.files.length)throw Error("请分别选择本批次的两份答卷。");
      const papers=await read([a.files[0],b.files[0]]);
      const data=await call("review",{papers});
      reviews.replaceChildren(result(data));reviews.scrollIntoView({block:"start"});
    });
    const collect=btn("汇总试用记录",async()=>{
      if(!trials.files.length||trials.files.length>40)throw Error("请选择 1 至 40 份试用记录。");
      const papers=await read([...trials.files]);
      const data=await call("trials",{papers});
      stats.replaceChildren(trialReport(data));stats.scrollIntoView({block:"start"});
    });
    return div("lab stack",
      panel("同一份证据，两个人会作出相同判断吗？",stack(
        row(tag(info.market+" 道历史行情题"),tag(info.notes+" 道纪要情景题"),tag("本机生成 · 离线作答")),
        text("请两位研究者在看不到彼此结论、证券代码、日期和后续行情的情况下独立判读。收到两份答卷后，再与程序规则和原文对照。"),
        warn("这是一组固定练习。请勿先看答案或把同一人的重复作答当成两人独立研究。任务文件不记录身份，校验值不能证明答题人是谁。"))),
      panel("1　分发任务",stack(
        text("先生成并下载两份 HTML，各交给一位研究者。对方只需浏览器，无需安装研究台。选完各题后导出匿名 JSON 发还组织者。"),
        issue(false))),
      panel("2　收齐后揭晓",stack(
        text("请保留两份原始 JSON。不同批次或重复答卷不能合并。文件不会自动保存在工作台。"),
        div("lab-grid",field("A 卷 JSON",a),field("B 卷 JSON",b)),row(reveal))),reviews,
      panel("另一项实验 · 首次使用记录",stack(
        text("请为每位首次使用者生成一份独立的试用表，配合项目使用。无需填写姓名、联系方式或账户信息。"),
        row(info.tasks.map(x=>tag(x))),issue(true),
        text("每次可选择 1 至 40 份试用 JSON。没有导入前没有试用结果，自动化测试不计入试用。"),
        field("匿名试用记录",trials),row(collect))),stats);
  });
})();
