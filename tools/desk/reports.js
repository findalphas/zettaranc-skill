(() => {
  "use strict";
  const {h,div,btn,api,register,row,stack,plain,table,field,input,select,panel,tag,go,toast,confirm,choose,empty,icon}=Desk;
  const kind=n=>n.startsWith("week-")?"周报":n.startsWith("month-")?"月报":"日报";
  const title=n=>kind(n)+" · "+n.slice(-10);
  const sub=t=>div("sub",t);
  function documentView(text){
    // 仅解析本项目报告用到的文本结构。外部文字不转成链接或 HTML。
    const out=h("article",{class:"prose",tabIndex:0,"aria-label":"报告正文"});
    const lines=text.split(/\r?\n/);
    for(let i=0;i<lines.length;i++){
      const value=lines[i].trim();
      if(!value) continue;
      if(value.startsWith("|")&&lines[i+1]?.startsWith("|---")){
        const split=line=>line.trim().slice(1,-1).split("|").map(x=>x.trim());
        const rows=[];
        i++;
        while(lines[i+1]?.startsWith("|"))rows.push(split(lines[++i]));
        out.append(table(split(value),rows));
      }else if(/^#{1,4} /.test(value)){
        out.append(h("h3",null,value.replace(/^#+ /,"")));
      }else if(value.startsWith("**")&&value.endsWith("**")){
        out.append(div("note",value.slice(2,-2)));
      }else{
        out.append(h("p",null,value.replace(/^- /,"• ")));
      }
    }
    return out;
  }
  function download(name,value){
    const url=URL.createObjectURL(new Blob([value],{type:"text/plain;charset=utf-8"}));
    h("a",{href:url,download:name}).click();setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
  async function generator(ctx){
    if(ctx.demo){
      const run=async()=>{
        if(!await confirm("重新生成模拟报告","用项目内置数据新建独立的五日复盘，包含日报、周报及月报。现有报告会保留。","生成模拟报告"))return;
        const out=await api("desk.demo");toast("已生成 7 份模拟报告");return choose(out.archive,out.day,"reports",{open:out.day});
      };
      return panel("模拟复盘",div("row between",plain("6 月 8 日至 12 日 · 5 个交易日，模拟行情与账本","muted"),btn("重新生成模拟报告",run)));
    }
    const {pools}=await api("pool.list");
    if(!pools.length)return empty("从股票池开始","导入证券代码及行情后，即可生成第一份个人日报。",btn("管理股票池",()=>go("pools"),"primary"));
    const {config}=await api("settings.get"), {accounts}=await api("research.accounts");
    const pool=select(pools.map(p=>[p.id,p.name+" · "+p.count+" 只"]),ctx.params.pool||config.pool);
    const date=input("",{type:"date",max:ctx.today}),account=select([]),mode=select([]);
    const separate=input("",{type:"checkbox"}),hint=div("note");
    const selected=()=>pools.find(p=>p.id===pool.value);
    function dates(){
      const same=accounts.filter(a=>a.day===date.value);
      account.replaceChildren(h("option",{value:""},"不关联持仓"),
        ...same.map(a=>h("option",{value:a.id},a.day+" · "+a.id.slice(-8))));
      account.disabled=!same.length;
    }
    function source(){
      const p=selected();
      hint.textContent=mode.value==="csv"?"已配齐本地行情 "+p.ready+" / "+p.count+" 只。缺失项目会单独列出。":
        mode.value==="live"?"确认后查询公开行情，包含所选代码、市场及行业基准。持仓和成交记录留在本机。":
        "仅使用本机已缓存的行情快照。没有匹配快照时请先导入 CSV 或明确选择联网。";
    }
    function reset(){
      const p=selected();
      mode.replaceChildren(h("option",{value:"csv"},"本地 CSV"));
      const csvOnly=p.basis==="raw"||p.market==="KR";
      if(!csvOnly)mode.append(h("option",{value:"cache"},"已有缓存"),h("option",{value:"live"},"联网收盘行情"));
      if(!csvOnly&&config.mode!=="live")mode.value=config.mode;
      date.value=p.latest||ctx.today;dates();source();
    }
    pool.onchange=reset;mode.onchange=source;date.onchange=dates;reset();
    async function run(){
      const selectedPool=selected();
      const payload={day:date.value,mode:mode.value,pool:pool.value,revision:selectedPool.revision,account:account.value,separate:separate.checked};
      const codes=[...new Set(selectedPool.rows.flatMap(r=>[r.symbol,r.benchmark,r.sector]).filter(Boolean))];
      const impact=payload.mode==="live"?"将向行情源查询 "+codes.join("、")+"。不会上传持仓数据。":"只读取本机数据。";
      if(!await confirm("生成 "+payload.day+" 日报",selectedPool.name+" · "+mode.selectedOptions[0].text+"\n"+impact+
        (payload.account?"\n关联同日持仓 "+payload.account:"")+(payload.separate?"\n另建归档，本次不引用前期判断。":"\n按股票池及来源归档，已有报告不会覆盖。"),payload.mode==="live"?"确认联网并生成":"确认生成"))return;
      const out=await api("desk.generate",{...payload,confirmed:true});
      toast("日报已保存，有效 "+out.count+" 项，失败 "+out.failures.length+" 项");
      return choose(out.archive,out.day,"reports",{open:out.day});
    }
    return panel("生成个人日报",[
      div("grid2",field("股票池",pool),field("数据来源",mode),field("交易所当地日期",date),field("同日持仓版本",account)),hint,
      div("row between",h("label",{class:"row"},separate,"另建归档复算"),btn("生成日报",run,"primary"))
    ],btn("管理股票池",()=>go("pools"),"quiet"));
  }
  const labels={signal:"信号程序",registry:"规则目录",reference:"知识库",calendar:"交易日历",context:"复盘程序",configuration:"输入配置"};
  register("reports",async ctx=>{
    const archive=ctx.archive,choice=ctx.archives.find(a=>a.id===archive);
    const gen=await generator(ctx);
    if(!choice)return gen;
    const files=choice.files;
    const nav=div("tabs"), picker=div("row"), view=stack();
    let file=files.includes(ctx.params.open)?ctx.params.open:ctx.day;
    let filter=kind(file),seq=0;
    function tabs(){
      nav.replaceChildren(...["日报","周报","月报"].map(k=>btn(k+" "+files.filter(n=>kind(n)===k).length,()=>{
        filter=k;file=files.find(n=>kind(n)===k);return show();
      },k===filter?"active":"")));
    }
    async function generate(freq){
      const name=freq+"-"+ctx.day;
      if(files.includes(name)){file=name;filter=kind(name);return show()}
      if(!await confirm("汇总"+kind(name),"使用同一归档中截至 "+ctx.day+" 的本期日报。汇总结果会保存在本机。","生成"+kind(name)))return;
      await api("desk.period",{archive,day:ctx.day,frequency:freq});toast("已生成"+kind(name));
      return go("reports",{open:name});
    }
    const period=[["week","周报"],["month","月报"]].map(([freq,k])=>btn(
      (files.includes(freq+"-"+ctx.day)?"打开":"生成")+k,()=>generate(freq)));
    const load=name=>api("desk.report",{archive,name});
    async function show(){
      const n=++seq;
      tabs();picker.replaceChildren();
      if(!file){view.replaceChildren(empty("本归档暂无"+filter,"选择顶部的交易日后，可汇总本期日报。"));return}
      const selected=file, day=selected.slice(-10);
      const list=files.filter(v=>kind(v)===filter);
      const pick=select(list.map(v=>[v,title(v)]),selected,{"aria-label":"选择报告",onchange:e=>{file=e.target.value;show().catch(()=>{})}});
      picker.append(pick);
      view.replaceChildren(sub("正在核对归档…"));
      let record;
      try{record=await load(selected)}catch(e){view.replaceChildren(div("note caution",e.message));return}
      if(seq!==n)return;
      const {report:r,text,path}=record,check=stack();
      const compare=select([["","选择对照期"],...list.filter(v=>v!==selected).map(v=>[v,title(v)])],"",{"aria-label":"对照期"});
      const documents=div("",documentView(text));
      if(list.length>1){
        picker.append(compare);
        compare.onchange=async()=>{
          const other=compare.value;
          if(!other){documents.className="";documents.replaceChildren(documentView(text));return}
          const result=await load(other);
          if(compare.value!==other)return;
          documents.className="document-compare";documents.replaceChildren(...[[selected,text],[other,result.text]].map(([d,v])=>
            stack(h("strong",null,title(d)),documentView(v))));
        };
      }
      async function inspect(replay,trace){
        try{
          const info=await api("desk.verify",{archive,name:selected,replay,trace});
          const items=[row(tag(info.changes.length?"检测到版本变化":"校验通过",info.changes.length?"warn":"good"),info.scope)];
          if(info.previous)items.push(sub(info.previous));
          if(info.changes.length)items.push(div("note caution","变化项　"+info.changes.map(k=>labels[k]||k).join("、")));
          if(info.trace){
            const t=info.trace;
            items.push(sub(t.note),...t.rules.map(a=>row(tag(a.profile==="base"?"基线":"实验"),btn(a.id,()=>go("knowledge",{q:a.topic}),"text"),
              a.condition,a.refs.map(ref=>btn(ref,()=>go("knowledge",{q:ref}),"quiet")))));
            items.push(t.rows.length?table(["证券","当前信号","反证","检验"],t.rows.map(x=>[
              x.symbol,x.signal?.type||x.events.map(e=>e.event).join("、")||"—",x.counter.join("。"),x.study?.label||"无对应检验"
            ])):sub("该日报没有相关信号。"));
          }
          check.replaceChildren(...items);
        }catch(e){check.replaceChildren(div("note caution",e.message))}
      }
      const actions=row(btn("核验归档",()=>inspect(false)),btn("导出 Markdown",()=>download(selected+".md",text)),
        btn("导出 JSON",()=>download(selected+".json",JSON.stringify(r,null,2))));
      const meta=r.evidence_lock;
      const detail=[];
      if(!r.frequency&&meta){
        const trace=input("B2",{placeholder:"B2 或 W362","aria-label":"规则或来源",size:14});
        actions.append(btn("复算信号",()=>inspect(true),"primary"));
        detail.push(row(trace,btn("追查规则",()=>inspect(false,trace.value.trim())),sub("关联信号、反证与历史检验")));
        const versions=meta.versions;
        detail.push(h("details",null,h("summary",null,"封存记录与版本"),stack(
          sub("封存时间 "+meta.frozen_at),sub("日历 "+versions.calendar.version+" · 规则目录 "+versions.registry.version),
          sub("行情 SHA-256 "+meta.inputs_sha256),sub("配置指纹 "+meta.configuration),
          sub("知识库仅作参照，信号复算不重算组合与研究统计。"))));
      }
      const failures=(r.failures||[]).map(f=>div("note caution",f.id+"　"+f.reason));
      const overview=row(tag("V"+r.version),tag(r.synthetic?"模拟":"个人",r.synthetic?"warn":"good"),
        tag(r.partial?"部分缺项":"已归档",r.partial?"warn":"good"),
        plain(r.frequency?"来源日报 "+r.dates.length+" 份":"有效 "+r.rows.length+" / "+r.requested,"muted"),
        btn("定位到研究首页",()=>choose(archive,r.frequency?r.dates.at(-1):day,"home"),"quiet"));
      view.replaceChildren(overview,...failures,actions,...detail,check,sub(path),documents);
    }
    await show();
    return stack(gen,panel("报告归档", [div("row between",nav,picker),sub("汇总截止日 "+ctx.day+"　·　"+choice.name),view],period));
  });
})();
