(() => {
  "use strict";
  const {api,h,btn,input,table,row,div,stack,field,select,panel,tag,icon,go}=window.Desk;
  const sub=(...nodes)=>div("sub",...nodes);
  const bold=value=>h("strong",null,value);
  const details=(title,...nodes)=>h("details",null,h("summary",null,title),stack(nodes));
  const short=value=>value?h("code",{title:value},value.slice(0,12)):"—";
  const bj=new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",
    day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
  function time(value) {
    if(!value) return "未记录";
    const t=new Date(value);
    if(!Number.isFinite(t.getTime())) return String(value);
    const fraction=String(value).match(/\.(\d+)(?:Z|[+-]\d{2}:\d{2})$/);
    return bj.format(t)+(fraction?"."+fraction[1]:"");
  }
  const local=value=>(value.length===16?value+":00":value)+"+08:00";

  function listing(headers,records,render,message="未见可用资料。") {
    if(!records.length) return div("st-empty",message);
    const host=div("stack"),size=12;
    function show(i) {
      const end=Math.min(records.length,i+size);
      const grid=table(headers,records.slice(i,end).map(render));
      grid.tabIndex=0;
      grid.setAttribute("aria-label",headers.join("、"));
      host.replaceChildren(grid);
      if(records.length<=size) return;
      const prev=btn("上一页",()=>show(i-size),"small"),next=btn("下一页",()=>show(end),"small");
      prev.disabled=i===0;
      next.disabled=end>=records.length;
      host.append(div("row end",prev,sub((i+1)+"–"+end+" / "+records.length),next));
    }
    show(0);
    return host;
  }

  function downloads(kind,id,r,verifier) {
    function save(ext,data) {
      const url=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));
      const filename=[kind,r.demo?"demo":"study",id.replace(/[^\w.-]/g,"_"),r.day,r.fingerprint.slice(0,8)].join("-");
      h("a",{href:url,download:filename+"."+ext}).click();
      setTimeout(()=>URL.revokeObjectURL(url),2000);
    }
    return row(btn("导出 Markdown",()=>save("md",r.markdown)),
      btn("导出 JSON",()=>save("json",r.json_text),"primary"),
      btn("选择报告复核",()=>{verifier.open=true;verifier.querySelector("input").focus()}));
  }

  function verifierBox(kind,label) {
    const file=input("",{type:"file",accept:".json,application/json","aria-label":"选择"+label+" JSON 报告"});
    const note=h("div",{role:"status"});
    file.onchange=()=>note.replaceChildren();
    const verify=btn("复核 JSON",async()=>{
      const selected=file.files[0];
      const current=()=>file.isConnected&&selected===file.files[0];
      const warn=msg=>note.replaceChildren(div("note caution",msg));
      if(!selected) return warn("请选择此前导出的"+label+" JSON 报告。");
      if(selected.size>6*1024*1024) return warn(kind==="journal"?"超过 6 MiB。16 MiB 以内的日志可在项目根目录用 Python 3.14 或更高版本复核。仅有便携版时请按命令行指南替换解释器路径。运行 python -B -X utf8 zettaranc-research/scripts/journal.py verify 文件路径。":"超过 6 MiB，请使用 --verify 离线复核。");
      note.replaceChildren(sub("正在按原版数据重算…"));
      let report_text;
      try {report_text=new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer())}
      catch {if(current()) warn("请选择 UTF-8 编码的 JSON 文件。");return}
      if(!current()) return;
      try {
        const res=await api(kind+".verify",{report_text});
        if(!current()) return;
        if(!res.verified) return warn("复核未通过，请核对文件。");
        note.replaceChildren(div("note",row(bold("已按原版本重算一致"),res.id,res.day,
          "报告 ",short(res.fingerprint),res.head?"日志 ":"批次 ",short(res.head||res.revision))));
      } catch(e) {if(current()) warn("报告复核未通过。"+e.message)}
    });
    return details("复核已导出的报告",sub("选择当前模式导出的原始 JSON。复核不改变当前查询。"),row(file,verify),note);
  }

  // 共用日期、可见截止和批次选择。条件变化后清空旧结果，迟到的请求不得覆盖新查询。
  async function queryPage(ctx,{kind,label,guide,example,queryLabel,dayLabel,action,title,presets,query},report) {
    const root=div(kind+" report-page stack"),verifier=verifierBox(kind,label);
    const file=kind+"-demo.json";
    const template=h("a",{href:"/zettaranc-research/data/"+file,download:file},
      icon("down",15)," 下载"+label+"模板");
    const versions=ctx.demo?{revisions:[]}:await api(kind+".list");
    const sources=row(template,btn("前往数据质量",()=>go("quality"),"small"));
    if(!ctx.demo&&!versions.revisions.length) {
      root.append(panel("准备个人"+label+"资料",[
        div("note",guide),
        sub("在数据质量页预览并保存完整批次，再回来填写"+queryLabel+"。也可以切换到模拟研究练习。"),sources,verifier]));
      return root;
    }
    const now=time(new Date());
    const demoDay="2026-06-12";
    const demoDate=date=>date.length===2?demoDay.slice(0,8)+date:date;
    const q=input(ctx.demo?example:"",{id:kind+"-query",maxLength:80,required:true,autocomplete:"off",placeholder:"例如 "+example});
    const day=input(ctx.demo?demoDay:now.slice(0,10),{id:kind+"-day",required:true,type:"date"});
    const at=input(ctx.demo?demoDay+"T23:00":now.replace(" ","T"),
      {id:kind+"-at",type:"datetime-local",required:true,step:1});
    const strict=input("",{id:kind+"-strict",type:"checkbox"});
    const revision=select([["","最新可用批次"],...versions.revisions.map(x=>
      [x.revision,time(x.imported)+" · "+x.count+" 条 · "+x.revision.slice(0,12)])],"",{id:kind+"-revision"});
    const vintage=input("",{type:"datetime-local",step:1,id:kind+"-vintage"});
    const past=ctx.demo?null:details("回看历史批次",div("grid2",
      field("个人资料批次 · 北京时间",revision),field("本机入库截止 · 北京时间",vintage)),
      sub("选择已在入库截止时刻保存的批次。留空取范围内最新版本。"));
    const message=h("div",{role:"status",class:"note caution",hidden:true});
    const result=div("stack");
    let seq=0,manualTime=false;
    const calculate=btn(action,run,"primary");
    // 额外参数与主查询共同失效、校验和恢复预设，避免显示上一套口径的结果。
    const {form,controls={}}=query?query({q,day,at,calculate}):{
      form:div("mc-query",field(queryLabel,q),field(dayLabel,day),
        field("可用截止 · 北京时间",at),calculate)
    };
    const extra=Object.entries(controls),defaults=extra.map(([,c])=>c.value);
    const demos=ctx.demo?div("row mc-presets",...presets.map(([name,date,hour,collected,symbol])=>{
      const preset=btn(name,()=>{
        q.value=symbol||example;
        extra.forEach(([,c],i)=>{c.value=defaults[i];c.setCustomValidity("")});
        day.value=demoDate(date);
        at.value=day.value+"T"+hour;
        manualTime=false;
        strict.checked=!!collected;
        return run();
      },"small");
      preset.title=demoDate(date)+" "+hour+" 北京时间"+(collected?" · 严格模式":"");
      return preset;
    })):null;
    const toolbar=panel(title,[
      form,
      div("row between",h("label",{class:"row muted"},strict,"仅用当时已采集的资料"),demos),
      past,verifier,message
    ],ctx.demo?[tag("模拟数据","info"),template]:sources);

    function dirty(text) {
      seq++;
      demos?.querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed","false"));
      message.hidden=false;
      message.textContent=text;
      result.replaceChildren();
    }
    toolbar.addEventListener("input",event=>{
      if(!verifier.contains(event.target)) dirty("条件已变更，请"+action+"。");
    });
    at.oninput=()=>{manualTime=true};
    day.onchange=()=>{
      if(day.value&&!manualTime) at.value=day.value+"T23:00";
    };
    q.onkeydown=ev=>{if(ev.key==="Enter"&&!ev.isComposing) calculate.click()};
    async function run() {
      if(past&&!vintage.validity.valid) past.open=true;
      for(const c of [q,day,at,vintage,...Object.values(controls)]) {
        if(!c.reportValidity()) return;
        if(c.required&&!c.value.trim()) {c.focus();return}
      }
      const params={q:q.value.trim(),day:day.value,at:local(at.value),strict:strict.checked};
      for(const [key,c] of extra) params[key]=c.type==="number"?c.valueAsNumber:c.value.trim();
      if(revision.value) params.revision=revision.value;
      if(vintage.value) params.vintage=local(vintage.value);
      dirty("正在核对"+label+"资料…");
      const token=seq;
      try {
        const r=await api(kind+".run",params);
        if(token!==seq) return;
        result.replaceChildren(report(r,verifier));
        message.hidden=true;
        demos?.querySelectorAll("button").forEach((b,i)=>{
          const [,date,hour,collected,symbol]=presets[i];
          b.setAttribute("aria-pressed",String(params.q===(symbol||example)&&r.day===demoDate(date)&&
            extra.every(([,c],index)=>c.value===defaults[index])&&
            time(r.at)===r.day+" "+hour+":00"&&r.strict===!!collected));
        });
      } catch(e) {
        if(token!==seq) return;
        message.textContent=e.message+" 请核对"+queryLabel+"、资料批次与截止时间。";
        if(!e.shown) throw e;
      }
    }
    root.append(toolbar,result);
    if(ctx.demo) await run();
    else result.append(div("note","输入资料中的"+queryLabel+"后"+action+"。可以先在数据质量页核对各项资料的可见时间。"));
    return root;
  }

  window.Desk.reportTools={sub,bold,details,short,time,local,listing,downloads,verifierBox,queryPage};
})();
