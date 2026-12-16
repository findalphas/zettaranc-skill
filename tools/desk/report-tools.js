(() => {
  "use strict";
  const {api,h,btn,input,table,row,div,stack}=window.Desk;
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
      if(selected.size>6*1024*1024) return warn("超过 6 MiB，请使用 --verify 离线复核。");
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
          "报告 ",short(res.fingerprint),"批次 ",short(res.revision))));
      } catch(e) {if(current()) warn("报告复核未通过。"+e.message)}
    });
    return details("复核已导出的报告",sub("选择当前模式导出的原始 JSON。复核不改变当前查询。"),row(file,verify),note);
  }

  window.Desk.reportTools={sub,bold,details,short,time,local,listing,downloads,verifierBox};
})();
