(() => {
  "use strict";
  const $=id=>document.getElementById(id), main=$("main"), routes=new Map();
  const pages=[
    ["home","今日市场","M3 11 12 3l9 8v10h-6v-7H9v7H3z"],
    ["lab","一键研究","M3 5h18v14H3zM7 15l4-5 3 2 4-4M7 19v2m10-2v2"],
    ["records216","研究快照","M6 3h12v18H6zM9 8h6M9 12h6M9 16h4"],
    ["sectors216","六大产业专题","M3 20h18V9l-6 3V7l-6 3V4H3Z"],
    ["factor216","选股与择时实验","M3 3h18v18H3zM3 12h18M12 3v18"],
    ["prospect216","连续前瞻观察","M3 19V5m0 14h18M5 14l4-5 4 4 7-8"],
    ["blind216","独立盲测","M5 4h14v16H5ZM8 12l3 3 5-6"],
    ["global215","全球数据与公司研究","M12 3a9 9 0 1 0 .01 0M3 12h18M12 3Q3 12 12 21Q21 12 12 3Z"],
    ["memory215","存储产业研究","M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"],
    ["markets","市场研究","M3 19h18M4 14l5-6 4 4 7-8m-6 0h6v6"],
    ["macro","宏观与市场状态","M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3Q4 12 12 21Q20 12 12 3Z"],
    ["pools","股票池","m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"],
    ["stock","个股研究","M5 4v4m0 8v4M3 8h4v8H3zM12 2v3m0 7v5M10 5h4v7h-4zM19 7v4m0 7v4m-2-11h4v7h-4z"],
    ["compare","多策略比较","M3 5h5v14H3ZM10 9h5v10h-5ZM17 3h4v16h-4Z"],
    ["structure","市场结构与资金行为","M3 4v16h18M7 16v-4m5 4V9m5 7v-5M6 8l5-4 5 3 5-4"],
    ["events","事件与预期差","M5 4h14a2 2 0 0 1 2 2v14H3V6a2 2 0 0 1 2-2M7 2v4m10-4v4M3 9h18M6 16l3-3 3 3 5-5"],
    ["supply","产业链与供需","M3 4h7v5H3zM14 15h7v5h-7zM3 15h7v5H3zM10 6.5h7.5V15M6.5 9v6"],
    ["valuation","财务与估值","M4 4h16v16H4zM4 9h16M10 9v11m3-4 2-3 2 1 3-4"],
    ["portfolio","持仓管理","M3 7h18v13H3zM8 7V4h8v3m-13 5q9 3 18 0m-9 0v3"],
    ["sim215","连续模拟账户","M3 5h16v14H3ZM13 10h8v5h-8ZM6 8h4"],
    ["allocation","组合风险与归因","M10 3a9 9 0 1 0 11 11H10ZM14 2v8h8a9 9 0 0 0-8-8Z"],
    ["knowledge","知识中心","M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15"],
    ["universe215","全球历史验证","M3 20h18M6 16v-4m5 4V6m5 10V9M3 3h18"],
    ["study","历史验证","M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v6l3 2"],
    ["monitor","策略持续监测","M2 12h5l3-8 4 16 3-8h5"],
    ["journal","决策日志与复盘","M5 3h13a1 1 0 0 1 1 1v16H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM7 3v17m3-13h6m-6 4h6m-6 4h3"],
    ["reports","报告中心","M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h6"],
    ["quality","数据质量","M4 4h16v16H4zM4 9h16M9 4v16m3-5 2 2 4-5"],
    ["automation","自动化中心","M12 3a9 9 0 1 0 9 9M12 7v5l3 2M17 2v6l5-3z"],
    ["settings","本机设置","M3 6h7m4 0h7M3 12h12m4 0h2M3 18h3m4 0h11M10 4h4v4h-4zM15 10h4v4h-4zM6 16h4v4H6z"]
  ];
  const glyphs={menu:"M3 5h18M3 12h18M3 19h18",refresh:"M4 11a8 8 0 1 1 2 6m-2-12v6h6",
    power:"M12 2v10M7 5a9 9 0 1 0 10 0",link:"M13 4h7v7M20 4 10 14M9 5H4v15h15v-5",
    right:"M9 5l7 7-7 7",check:"m4 13 5 5 11-12",plus:"M12 4v16M4 12h16",date:"M3 6h18v15H3zM7 3v6M17 3v6M3 11h18",
    alert:"m12 3 10 18H2zM12 10v4m0 3v.1",down:"M4 12l8 8 8-8M12 4v16",bars:"M4 20V9h3v11zm7 0V3h3v17zm7 0V7h3v13z"};
  function icon(key,size=18) {
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg"),p=document.createElementNS(svg.namespaceURI,"path");
    for(const [k,v] of Object.entries({viewBox:"0 0 24 24",width:size,height:size,fill:"none",stroke:"currentColor","stroke-width":"1.8","stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":"true"})) svg.setAttribute(k,v);
    p.setAttribute("d",glyphs[key]||pages.find(r=>r[0]===key)?.[2]||key); svg.append(p);return svg;
  }
  function h(name,attrs,...children){
    const n=document.createElement(name);
    for(const [key,v] of Object.entries(attrs||{})){
      if(v===null||v===undefined) continue;
      if(/^on/i.test(key)&&typeof v==="function") n.addEventListener(key.slice(2).toLowerCase(),v);
      else if(key==="class"||key==="className") n.className=v;
      else if(key==="dataset") Object.assign(n.dataset,v);
      else if(key.startsWith("aria-")||key.startsWith("data-")||key==="role") n.setAttribute(key,v);
      else if(key in n && !["style","innerHTML","outerHTML","list","form"].includes(key)) n[key]=v;
      else if(v!==false) n.setAttribute(key,v);
    }
    n.append(...children.flat(Infinity).filter(x=>x!==null&&x!==undefined&&typeof x!=="boolean"));
    return n;
  }
  const div=(cls,...nodes)=>h("div",{class:cls},...nodes), stack=(...nodes)=>div("stack",...nodes), row=(...nodes)=>div("row",...nodes);
  const plain=(t,cls="")=>h("span",{class:cls},t), tag=(text,kind="")=>plain(text,"tag "+kind);
  const register=(key,fn)=>routes.set(key,fn);
  const fmt=(n,d=2)=>n==null||n===""||!Number.isFinite(+n)?"—":Number(n).toLocaleString("zh-CN",{minimumFractionDigits:d,maximumFractionDigits:d});
  const pct=n=>n==null?"—":(n>0?"+":"")+fmt(n)+"%";
  const signed=n=>plain(pct(n),"num "+(n>0?"positive":n<0?"negative":""));
  const input=(value="",attrs={})=>h("input",{value,...attrs});
  function select(opts,value,attrs={}){
    const node=h("select",attrs,opts.map(x=>Array.isArray(x)?h("option",{value:x[0]},x[1]):h("option",{value:x},x)));
    if(value!=null&&[...node.options].some(o=>o.value===String(value)))node.value=value;
    return node;
  }
  const field=(label,ctl,hint)=>h("label",{class:"field"},plain(label,"caption"),ctl,hint?plain(hint,"sub"):null);
  // Date 只能保存毫秒。只转换整秒的时区，微秒沿用账本原文。
  const beijing=new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",
    month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
  function replayTime(iso){
    if(!iso)return "";
    const fraction=iso.match(/\.\d+(?=Z|[+-])/)?.[0]||"";
    return beijing.format(new Date(iso.replace(fraction,"")))+fraction;
  }
  function replayInput(label,iso,required=true){
    const [date,digits=""]=replayTime(iso).split(".");
    const clock=input(date.replace(" ","T"),{type:"datetime-local",step:1,required});
    const fraction=input(digits,{type:"text",inputMode:"numeric",pattern:"[0-9]{1,6}",size:9,
      placeholder:"可留空",title:"小数点后的 1 至 6 位数字，如 003 表示 0.003 秒"});
    function read(){
      clock.required=required||!!fraction.value;
      if(!clock.reportValidity()||!fraction.reportValidity())return null;
      if(!clock.value)return "";
      const stamp=clock.value.length===16?clock.value+":00":clock.value;
      return stamp+(fraction.value?"."+fraction.value:"")+"+08:00";
    }
    return {fields:[field(label,clock),field("小数秒（最多 6 位）",fraction)],read};
  }
  const table=(headers,data)=>div("tablewrap",h("table",null,h("thead",null,h("tr",null,headers.map(x=>h("th",{scope:"col"},x)))),
    h("tbody",null,data.map(cols=>h("tr",null,cols.map(cell=>h("td",null,cell)))))));
  const panel=(title,body,actions)=>h("section",{class:"panel"},title?div("panel-head",h("h2",null,title),actions?row(actions):null):null,div("panel-body",body));
  const empty=(title,desc,action)=>div("empty",icon("bars",31),h("h2",null,title),div("sub",desc),action);
  function toast(message,type=""){
    const n=div("toast "+type,message); $("message").append(n);
    const end=setTimeout(()=>n.remove(),type==="error"?7700:3500);
    n.onclick=()=>{clearTimeout(end);n.remove()};
  }
  function btn(label,fn,style=""){
    const n=h("button",{type:"button",class:style},label);
    n.addEventListener("click",async event=>{
      if(n.hasAttribute("aria-busy"))return;
      try{
        const p=fn(event);
        if(p&&typeof p.then==="function"){
          n.setAttribute("aria-busy","true");
          await p;
        }
      }catch(e){ if(!e.shown)toast(e.message,"error") }
      finally{n.removeAttribute("aria-busy")}
    });
    return n;
  }
  function confirm(title,message,label="确认"){
    return new Promise(resolve=>{
      const dialog=$("confirm");
      const cancel=btn("取消",()=>dialog.close("cancel"));
      dialog.replaceChildren(h("h2",{id:"confirm-title"},title),h("p",null,message),div("row end",cancel,btn(label,()=>dialog.close("yes"),"primary")));
      dialog.returnValue="cancel";
      dialog.onclose=()=>resolve(dialog.returnValue==="yes");dialog.showModal();cancel.focus();
    });
  }
  if(location.hash.startsWith("#start=")){
    sessionStorage.setItem("desk-key",location.hash.slice(7));
    history.replaceState(null,"","#home");
  }
  let demo=sessionStorage.getItem("desk-mode")!=="mine";
  let page="home", params={}, generation=0;
  async function api(action,data={}){
    try{
      const r=await fetch("/api/"+action,{method:"POST",headers:{"Content-Type":"application/json","X-Desk-Key":sessionStorage.getItem("desk-key")||""},
        body:JSON.stringify({...data,demo})});
      const payload=await r.json();
      if(!r.ok)throw new Error(payload.error||"操作失败。");
      return payload;
    }catch(error){
      if(error.name==="TypeError")error=new Error("本机服务已断开，请重新双击 Open.cmd。");
      toast(error.message,"error");error.shown=true;throw error;
    }
  }
  function drawer(open){
    document.body.classList.toggle("open",open);$("menu").setAttribute("aria-expanded",String(open));$("shade").hidden=!open;
    if(open)$("nav").querySelector('button[aria-current]')?.focus();
  }
  function go(name,p={}){
    drawer(false);
    const query=new URLSearchParams(p).toString(), hash="#"+name+(query?"?"+query:"");
    if(location.hash===hash)return render();
    location.hash=hash;
  }
  function switchMode(m){
    if(m===demo)return;
    demo=m;sessionStorage.setItem("desk-mode",m?"demo":"mine");
    if(location.hash!=="#"+page)location.hash=page;
    else return render();
  }
  function choose(archive,day,name=page,p={}){
    sessionStorage.setItem("archive"+demo,archive||"");
    sessionStorage.setItem("day"+demo,day||"");
    return go(name,p);
  }
  function tools(ctx){
    const current=ctx.archives.find(a=>a.id===ctx.archive);
    const segments=div("segment",...[["模拟研究",true],["个人研究",false]].map(([label,m])=>{
      const control=btn(label,()=>switchMode(m),demo===m?"active":"");
      control.setAttribute("aria-pressed",String(demo===m));return control;
    }));
    const archive=ctx.archives.length>1?select(ctx.archives.map(a=>[a.id,a.name]),ctx.archive,{"aria-label":"报告归档",class:"pick-archive",onchange:e=>choose(e.target.value,"")}):null;
    const date=current?div("date-select",icon("date",16),select(current.dates,ctx.day,{"aria-label":"复盘日期",onchange:e=>choose(ctx.archive,e.target.value,page,page==="stock"?params:{})})):null;
    const refresh=btn(icon("refresh"),()=>render(true),"icon-btn");
    refresh.title="重新读取本地数据";refresh.setAttribute("aria-label",refresh.title);
    $("tools").replaceChildren(...[segments,...(["prospect216","blind216","sectors216","records216","factor216","lab","global215","memory215","sim215","universe215","compare","journal","monitor","allocation","macro","structure","events","supply","valuation","quality","automation","settings"].includes(page)?[]:[archive,date]),refresh].filter(Boolean));
  }
  async function render(retain=false){
    const seq=++generation, [raw,query]=location.hash.slice(1).split("?");
    page=routes.has(raw)?raw:"home";params=Object.fromEntries(new URLSearchParams(query||""));
    const label=pages.find(x=>x[0]===page)[1];
    $("title").textContent=label;document.title=label+" · Z 哥研究台";
    for(const n of $("nav").querySelectorAll("button")){
      if(n.dataset.page===page)n.setAttribute("aria-current","page");else n.removeAttribute("aria-current");
    }
    for(const group of $("nav").querySelectorAll("details")){
      const active=group.querySelector('[aria-current="page"]');
      if(active)group.open=true;
    }
    $("progress").hidden=false;main.inert=true;main.setAttribute("aria-busy","true");
    if(!retain)main.replaceChildren();
    try{
      const ctx=await api("desk.state",{archive:sessionStorage.getItem("archive"+demo),day:sessionStorage.getItem("day"+demo)});
      if(seq!==generation)return;
      $("footer").querySelector(".build").textContent="v"+ctx.version;
      Object.assign(ctx,{demo,params,refresh:()=>render(true)});
      tools(ctx);
      const view=await routes.get(page)(ctx);
      if(seq!==generation)return;
      const warnings=ctx.warnings.map(msg=>div("note caution",msg));
      main.replaceChildren(...warnings,view);
      if(!retain)window.scrollTo(0,0);
    }catch(error){
      if(seq!==generation)return;
      main.replaceChildren(empty("暂时无法打开"+label,error.message,btn("重试",()=>render(),"primary")));
    }finally{
      if(seq===generation){main.inert=false;main.removeAttribute("aria-busy");$("progress").hidden=true}
    }
  }
  window.Desk={register,api,h,btn,field,select,input,table,panel,empty,tag,toast,confirm,go,fmt,pct,icon,choose,signed,row,div,stack,plain,switchMode,replayTime,replayInput};
  document.addEventListener("DOMContentLoaded",()=>{
    const labels=Object.fromEntries(pages.map(([key,label])=>[key,label]));
    const navigation=(key,label)=>{
      const control=btn([icon(key,19),label||labels[key]],()=>go(key));
      control.dataset.page=key;
      return control;
    };
    for(const [key,title] of [["home","今日市场"],["lab","研究一只股票"],["portfolio","我的持仓"],["factor216","历史验证"],["knowledge","Z 哥知识库"]]){
      $("nav").append(navigation(key,title));
    }
    $("nav").append(div("nav-group","更多工具"));
    for(const [title,keys] of [
      ["公司与产业",["global215","memory215","sectors216","valuation","supply","events"]],
      ["行情与信号",["markets","pools","stock","structure","macro","compare"]],
      ["持仓与复盘",["sim215","allocation","journal","records216","reports"]],
      ["实验与跟踪",["universe215","study","monitor","prospect216","blind216"]],
      ["数据与设置",["quality","automation","settings"]]
    ]){
      $("nav").append(h("details",{class:"nav-fold"},h("summary",null,title),keys.map(k=>navigation(k))));
    }
    $("menu").append(icon("menu"));$("menu").onclick=()=>drawer(!document.body.classList.contains("open"));
    $("shade").onclick=()=>drawer(false);
    $("skip").onclick=e=>{e.preventDefault();main.focus()};
    document.addEventListener("keydown",e=>{if(e.key==="Escape"&&document.body.classList.contains("open")){drawer(false);$("menu").focus()}});
    $("footer").append(h("a",{href:"/reader/index.html",target:"_blank",rel:"noopener"},icon("knowledge",17),"离线阅读页",div("spacer"),icon("link",14)),
      div("row",plain("本机运行","status"),plain("","build"),div("spacer"),btn([icon("power",16),"退出"],async()=>{
        if(await confirm("退出工作台","关闭本地服务并停止本次会话的任务。已保存的文件会保留。","退出")){
          await api("system.stop",{confirmed:true});
          sessionStorage.clear();document.body.replaceChildren(empty("工作台已关闭","下次双击 Open.cmd 可重新打开。"));
        }
      },"exit")));
    window.addEventListener("hashchange",()=>render());
    render();
  });
})();
