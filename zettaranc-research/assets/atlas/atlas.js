"use strict";
const $ = id => document.getElementById(id);
const db = JSON.parse($("data").textContent);
const {nodes, kinds} = db, weak = new Set(db.weak);
const all = Object.values(nodes), adj = new Map();
const norm = s => String(s || "").normalize("NFKC").toLowerCase().replace(/\s+/g,"");
const pretty = d => d ? [d.slice(0,4),d.slice(4,6),d.slice(6)].join("-") : "";
const cut = (s,n=60) => s.length > n ? s.slice(0,n-1)+"…" : s;
const title = row => row.kind==="paragraph" ? row.id : row.kind==="source" || row.kind==="session" ? row.label.slice(row.label.indexOf("　")+1) : row.label;
const linkKinds = ["概念引文","研读参照","释义依据","观点依据","摘要依据","所属日期页","收录观点","修正","反例","分歧","失效","补充","提出","延续","相关主题","辨析","同名索引","两库同列","网站链接","GitHub 链接","同词主题","同场参照","汇编索引","正文提及","材料字面命中"];
const colors = {concept:"#08796c",term:"#9c681b",source:"#305f9f",paragraph:"#456770",session:"#466474",event:"#754993",topic:"#754993",index:"#78561c"};
linkKinds.unshift("同址出处");
linkKinds.push("目录收录");
let active, visible, index, until=db.end, strict=db.strict, selected="", mode="map", endId="", purpose, type="", query="", recent=[];
const mobile = window.matchMedia("(max-width: 600px)");
const create = (tag, text, cls) => {
  const elem = document.createElement(tag);
  if (text !== undefined) elem.textContent=text;
  if (cls) elem.className=cls;
  return elem;
};
function btn(text, fn, cls) {
  const b=create("button",text,cls);
  b.type="button"; b.onclick=fn;
  return b;
}
function external(label,url) {
  if (!url || !/^(https?:\/\/|pages\/p\d+\.html(\b|#)|\.\.\/\.\.\/zettaranc-research\/(data\/|\.\.\/local\/updates\/))/i.test(url)) return null;
  const a=create("a",label+(/^https?:/i.test(url)?" ↗":""));
  a.href=url; a.target="_blank"; a.rel="noopener noreferrer";
  return a;
}
function edge(a,b,rel,rev) {
  if (!adj.has(a)) adj.set(a,[]);
  adj.get(a).push({id:b,rel,rev,weak:weak.has(rel)});
}
for (const [a,rel,b] of db.edges) {
  edge(a,b,rel,false); edge(b,a,rel,true);
}
for (const links of adj.values()) {
  links.sort((a,b)=>linkKinds.indexOf(a.rel)-linkKinds.indexOf(b.rel) ||
    a.rev-b.rev || nodes[b.id].cut.localeCompare(nodes[a.id].cut));
}
const near = id => (adj.get(id)||[]).filter(r=>visible.has(r.id));
const pill = row => create("span",kinds[row.kind],"pill "+row.kind);
const when = row => !row.cut ? "" : (row.proxy||row.origin==="微博纪要"?"来稿 ":"资料 ")+pretty(row.cut);
function rowButton(id, fn, hint="") {
  const n=nodes[id], button=btn("",fn,"row"), body=create("span");
  const name = n.kind==="paragraph" ? n.id+"　"+cut(n.detail,55) : cut(n.label,60);
  body.append(create("strong",name));
  const text = [hint, n.kind==="term" ? n.detail : n.author, n.origin, when(n)].filter(Boolean).join(" · ");
  if (text) body.append(create("small",text));
  button.append(pill(n),body);
  return button;
}
function pageRows(container,ids,fn,step=40) {
  container.replaceChildren();
  container.scrollTop=0;
  if (!ids.length) container.append(create("p","当前范围没有匹配项。可更换关键词或调整日期。","sub"));
  let pos=0;
  function more() {
    for (const id of ids.slice(pos,pos+step)) container.append(fn(id));
    pos+=step;
    if (pos<ids.length) {
      const button=btn("继续查看 · 还剩 "+(ids.length-pos)+" 项",()=>{button.remove();more();},"more");
      container.append(button);
    }
  }
  more();
}
function scope() {
  until=$("day").value.replaceAll("-","")||db.end;
  if (db.end && until>db.end) until=db.end;
  strict=db.strict||$("strict").checked;
  if (strict && !until) until=all.reduce((d,n)=>d>n.cut?d:n.cut,"");
  $("day").value=pretty(until);
  $("strict").checked=strict;
  visible = new Set();
  for (const n of all) {
    if (!until || (n.cut && n.cut<=until && n.day<=until && !(strict&&(n.origin==="微博纪要"||n.proxy)))) visible.add(n.id);
  }
  if (until) {
    for (const n of all) if (n.kind==="event" && !visible.has(n.ref)) visible.delete(n.id);
    for (const n of all) if (n.kind==="topic" && near(n.id).some(e=>nodes[e.id].kind==="event")) visible.add(n.id);
  }
  active=all.filter(n=>visible.has(n.id));
  const counters = new Map();
  for (const n of active) counters.set(n.kind,1+(counters.get(n.kind)||0));
  $("totals").replaceChildren();
  for (const k of ["concept","term","event","session","source"]) {
    if (!counters.has(k)) continue;
    const item=create("span");
    item.append(create("b",counters.get(k)),kinds[k]);$("totals").append(item);
  }
  const messages=[];
  if(db.adoption_note) messages.push(db.adoption_note);
  if (db.local) messages.push("本页含本地增量，请勿公开分享。");
  if (until) messages.push("按资料日筛选，隐藏全期概念和词表。"+(strict?"仅保留有明确资料日期的记录。":"微博纪要按来稿日期估算。"));
  if (!active.length) messages.push("此日前没有可见条目。");
  $("scope").classList.toggle("hidden",!messages.length);
  $("scope").textContent=messages.join(" ");
  $("reset").disabled=until===db.end && strict===db.strict;
  index=active.map(n=>({n,id:norm(n.id),name:norm(n.label),tags:(n.aliases||[]).map(norm),
    codes:(n.codes||[]).map(norm),body:norm([n.author,n.group,n.detail,n.note,n.warning].join(" "))}));
  const pins=until? ["V:volume","V:sequence","W362","20260415:W2","20260322:L16","W274"] :
    ["C:b2战法","C:关键k","C:筹码三段论","T009","T227","V:volume","20260322:L16","W362"];
  $("pins").replaceChildren(btn("浏览目录",()=>openFinder("directory")));
  for (const uid of pins.filter(id=>visible.has(id))) {
    const n=nodes[uid];
    $("pins").append(btn(n.kind==="source"?uid:title(n),()=>go(uid)));
  }
  recent=recent.filter(id=>visible.has(id));
  endId="";
  let next=selected;
  if (!visible.has(next)) next=pins.find(id=>visible.has(id))||active[0]?.id||"";
  go(next,false,true);
}
function ticker(s) {
  for(const [m,re,len] of [["hk","[0-9]{1,5}",5],["sh","6[0-9]{5}",6],["sz","[03][0-9]{5}",6],["us","[a-z]+",0]]) {
    const test=new RegExp("^"+m+"[.:]?("+re+")$|^("+re+")[.:]"+m+"$").exec(s);
    if(test) return (test[1]||test[2]).padStart(len,"0");
  }
  return /^\d{1,5}$/.test(s)?s.padStart(5,"0"):s;
}
function find() {
  query=norm($("query").value).replace(/^(\d{8}):(\d+)$/,"$1:l$2");
  const code=ticker(query), out=[];
  for (const r of index) {
    if(type && r.n.kind!==type) continue;
    const score = !query?Object.keys(kinds).indexOf(r.n.kind):
      r.id===query ? 0 : r.name===query || r.tags.includes(query) ? (r.n.kind==="concept"?1:2) :
      r.codes.includes(code)?3 : r.name.includes(query) || r.tags.some(t=>t.includes(query))?4 :
      r.body.includes(query) || r.id.includes(query)?5:99;
    if (score!==99) out.push([r.n.id,score,r.n.cut]);
  }
  out.sort((a,b)=>a[1]-b[1]||b[2].localeCompare(a[2]));
  $("summary").textContent=(purpose==="target"?"选择路径终点":"选择条目")+" · "+out.length+" 项";
  pageRows($("results"),out,([id])=>rowButton(id,()=>{
    $("finder").close();
    if (purpose==="target") {endId=id; drawPath();}
    else go(id);
  },nodes[id].kind==="term"?id:""));
}
function openFinder(goal) {
  purpose=goal; type=""; $("query").value="";
  $("types").replaceChildren();
  for (const [k,label] of Object.entries({"":"全部",...kinds})) {
    if(k && !active.some(n=>n.kind===k)) continue;
    const b=btn(label,()=>{
      type=k;
      for(const el of $("types").children) el.setAttribute("aria-pressed",el===b);
      find();
    });
    b.setAttribute("aria-pressed",k===""); $("types").append(b);
  }
  $("finder").showModal();
  if(goal==="directory" && !until) $("types").lastElementChild.click();
  else find();
  $("query").focus();
}
function byGroup(id) {
  const choices=[], seen=new Set(), list=near(id);
  function pick(r){if(r && !seen.has(r.id)) {choices.push(r);seen.add(r.id);}}
  // 平衡原段、主题、定义、来源及概念，避免大量字面命中淹没直接出处。
  for (const k of ["event","topic","source","paragraph","session","term","concept"]) {
    pick(list.find(x=>nodes[x.id].kind===k && !["正文提及","材料字面命中"].includes(x.rel)));
  }
  for (const r of list) pick(r);
  return choices;
}
function svgNode(tag,attrs,text) {
  const s=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [k,v] of Object.entries(attrs)) s.setAttribute(k,v);
  if(text!==undefined) s.textContent=text;
  return s;
}
function drawMap() {
  const box=$("diagram"), small=mobile.matches;
  box.replaceChildren();$("edgeCount").textContent="";
  if(!selected) {box.append(create("p","调整截止日后查看图谱。"));return;}
  const w=small?370:800,h=small?376:548,x=w/2,y=h/2;
  const choices=byGroup(selected).slice(0,small?6:8);
  const canvas=svgNode("svg",{viewBox:"0 0 "+w+" "+h,role:"group","aria-label":"点击节点继续探索"});
  const positions=small?[[185,40],[185,336],[83,106],[287,270],[287,106],[83,270]]:
    [[400,65],[121,274],[679,274],[400,483],[156,112],[644,112],[156,436],[644,436]];
  const cy=y;
  const layer=svgNode("g",{}), vertices=svgNode("g",{});
  canvas.append(layer,vertices);box.append(canvas);
  function vertex(n,px,py,r) {
    const isHub=!r;
    const cw=small?(isHub?165:158):(isHub?222:210),ch=small?(isHub?76:58):(isHub?96:78);
    const g=svgNode("g",{transform:"translate("+px+","+py+")"});
    const label=n.kind==="source"?n.id+" · "+title(n):title(n);
    if(r) {
      g.setAttribute("role","button");g.setAttribute("tabindex","0");g.setAttribute("class","vertex");
      g.setAttribute("aria-label",r.rel+" "+n.label);
      g.addEventListener("click",()=>go(n.id));
      g.addEventListener("keydown",ev=>{if(["Enter"," "].includes(ev.key)){ev.preventDefault();go(n.id);}});
      g.append(svgNode("title",{},r.rel+" · "+n.label));
    }else{
      g.append(svgNode("rect",{x:-cw/2-7,y:-ch/2-7,width:cw+14,height:ch+14,rx:21,class:"ring"}));
    }
    g.append(svgNode("rect",{x:-cw/2,y:-ch/2,width:cw,height:ch,rx:14,class:isHub?"hub":"panel"}));
    const meta = isHub?kinds[n.kind]+" · "+(n.kind==="concept"?n.group.replace(/^\d+-/,""):n.id) :
      kinds[n.kind]+" · "+r.rel;
    const fg=isHub?"#bde7dc":colors[n.kind],start=-cw/2+(small?13:17);
    g.append(svgNode("circle",{cx:start+4,cy:small?-11:-14,r:small?3:4,fill:fg}));
    const head=svgNode("text",{x:start+15,y:small?-7:-9,"font-size":small?11:13.5,fill:fg},meta);
    g.append(head);
    const font=small?(isHub?18:14):(isHub?23:17);
    const text=svgNode("text",{x:start,y:small?16:20,"font-size":font,"font-weight":650,fill:isHub?"white":"#173844"},label);
    g.append(text);vertices.append(g);
    const width=-2*start;
    let count=meta.length;
    while(count>2 && head.getComputedTextLength()>width-15) head.textContent=meta.slice(0,--count)+"…";
    let len=label.length;
    while (len>2 && text.getComputedTextLength()>width) text.textContent=label.slice(0,--len)+"…";
  }
  choices.forEach((r,i)=>{
    const [px,py]=positions[i];
    const d=small?"M"+x+" "+cy+" L"+px+" "+py :
        "M"+x+" "+cy+" C"+(x+(px-x)*.52)+" "+cy+" "+(px-(px-x)*.52)+" "+py+" "+px+" "+py;
    layer.append(svgNode("path",{d,class:r.weak?"edge weak":"edge"}));
    vertex(nodes[r.id],px,py,r);
  });
  vertex(nodes[selected],x,cy,null);
  if (!choices.length) layer.append(svgNode("text",{x,y:cy+94,"text-anchor":"middle",fill:"#516970","font-size":14},"当前范围无直接关联"));
  $("edgeCount").textContent="节点 "+choices.length+" / "+byGroup(selected).length;
}
function directLinks(n) {
  const links=create("div",undefined,"refs");
  function add(label,url){const a=external(label,url);if(a)links.append(a);}
  if(n.prev && visible.has(n.prev)) links.append(btn("← 上一段",()=>go(n.prev)));
  if(n.next && visible.has(n.next)) links.append(btn("下一段 →",()=>go(n.next)));
  add(n.kind==="event"?"查看依据":n.kind==="source"?"打开资料页":"阅读原页",n.link);
  add(n.origin==="微博纪要"?"整理者主页":"原始链接",n.source);
  add("概念页",n.site);add("GitHub 固定版",n.git);
  for (const [key,url] of Object.entries(n.external||{})) add(key+" 目录",url);
  return links;
}
function details() {
  const el=$("detail");
  el.replaceChildren();el.scrollTop=0;
  if (!selected) return;
  const n=nodes[selected],meta=create("div",undefined,"meta");
  meta.append(pill(n),create("span",n.id));
  if(n.origin||n.group) meta.append(create("span",n.origin||n.group));
  if(n.layer) meta.append(create("span",n.layer));
  el.append(meta,create("h2",n.kind==="paragraph"?"段落正文":title(n)));
  const info=[n.author, n.day && "讨论 "+pretty(n.day),when(n)].filter(Boolean);
  if(info.length) el.append(create("small",info.join(" · ")));
  el.append(create("p",n.detail,"chapter"));
  if (n.aliases?.length) el.append(create("p","检索词　"+n.aliases.join(" / "),"sub"));
  if(n.codes?.length) el.append(create("p","历史例码　"+n.codes.join(" / "),"sub"));
  if(n.note && n.note!==n.warning) el.append(create("p",n.note,"sub"));
  if(n.warning) el.append(create("p",(n.kind==="event"?"反证　":"辨析　")+n.warning,"warn"));
  if(n.batch) el.append(create("p","批次 "+n.batch+" · 采纳 "+(n.imported_at||"旧稿未记录"),"sub"));
  for(const receipt of n.receipts||[]) {
    el.append(create("p","候选 "+receipt.candidate+" · 发现 "+receipt.discovered_at+
      " · 审核 "+receipt.reviewed_at+" · 归档 "+receipt.run,"sub"));
  }
  for(const rule of n.rules||[]) {
    const detail=create("details"), summary=create("summary",rule.layer+" · "+rule.id);
    detail.append(summary,create("p",rule.condition),create("p",rule.failure,"warn"),create("p",rule.reason,"sub"));
    const refs=create("div",undefined,"refs");
    for(const ref of rule.refs) if(visible.has(ref)) refs.append(btn(ref,()=>go(ref)));
    detail.append(refs);
    el.append(detail);
  }
  if(n.kind==="term" && Object.keys(n.external).length) el.append(create("p","上游目录仅能定位到资料集，未定位单篇。","sub"));
  const links=directLinks(n);
  if(links.childElementCount) el.append(links);
  const relations=near(selected);
  const group=relations.find(r=>r.rev && r.rel==="目录收录");
  if(group) el.append(btn("同组浏览 · "+nodes[group.id].label,()=>go(group.id),"more"));
  function section(name,items,limit=5) {
    if(!items.length) return;
    el.append(create("h3",name));
    for(const r of items.slice(0,limit)) {
      const label=r.rev?"反查 · "+r.rel:r.rel;
      el.append(rowButton(r.id,()=>go(r.id),label));
    }
  }
  if (n.session && visible.has(n.session)) {
    const parent=nodes[n.session];
    el.append(create("h3","本段来自"),rowButton(n.session,()=>go(n.session)),create("p",parent.detail,"sub"));
    const a=external(parent.origin==="微博纪要"?"整理者主页":"来源地址",parent.source);
    if(a) el.append(a);
    section("同页资料",near(n.session).filter(r=>nodes[r.id].kind==="source"));
  }
  if(n.kind==="index") {
    section("目录条目",relations,12);
  } else if(n.kind==="topic") {
    section("观点沿革",relations.filter(r=>r.rel==="收录观点").reverse(),20);
  } else {
    const direct=relations.filter(r=>!r.weak&&r.rel!=="所属日期页");
    section(n.kind==="source"?"从这份材料反查":"查证与引用",direct,6);
  }
  const topics=relations.filter(r=>nodes[r.id].kind==="topic");
  if(n.kind==="concept"||n.kind==="term") {
    const seen=new Set(),differences=[];
    for(const r of topics) {
      for(const e of near(r.id)) {
        if(!seen.has(e.id)&&nodes[e.id].kind==="event"&&["分歧","反例","修正","失效"].includes(nodes[e.id].origin)){
          differences.push(e);seen.add(e.id);
        }
      }
    }
    section("相关主题中的分歧与反例",differences,4);
    section("近义与易混",relations.filter(r=>r.rel==="辨析"&&!r.rev),4);
  }
  if(relations.length) el.append(btn("查看全部 "+relations.length+" 条关系",()=>setMode("links"),"more"));
}
function drawLinks(reset=true) {
  const list=near(selected),select=$("relation");
  if(reset) {
    $("linkQuery").value="";
    select.replaceChildren(new Option("全部关系 · "+list.length,""));
    for (const key of new Set(list.map(x=>x.rel))) {
      select.add(new Option(key+" · "+list.filter(e=>e.rel===key).length,key));
    }
  }
  const q=norm($("linkQuery").value);
  const filtered=list.filter(r=>(!select.value||select.value===r.rel) &&
     (!q||norm(nodes[r.id].label+nodes[r.id].detail+r.id).includes(q)));
  pageRows($("allLinks"),filtered,r=>rowButton(r.id,()=>go(r.id),(r.rev?"← ":"→ ")+r.rel+(r.weak?" · 线索":"")));
}
function shortest() {
  if(selected===endId) return [];
  let layer=new Map([[selected,{cost:0,links:[]}]]);
  const seen=new Set([selected]);
  for(let i=0;i<6 && layer.size;i++){
    const next=new Map();
    for (const [here,route] of layer) {
      for (const r of near(here)) {
        if(seen.has(r.id)||(r.weak&&!$("loose").checked)) continue;
        const cost=route.cost+(r.weak?10:0)+(r.rev?1:0);
        if(next.has(r.id)&&next.get(r.id).cost<=cost) continue;
        next.set(r.id,{cost,links:[...route.links,r]});
      }
    }
    if(next.has(endId)) return next.get(endId).links;
    for(const id of next.keys()) seen.add(id);
    layer=next;
  }
  return null;
}
function drawPath() {
  $("startPoint").textContent=selected?"起点　"+nodes[selected].label:"没有可用起点";
  $("choose").disabled=!selected;
  $("choose").textContent=endId?"终点　"+cut(nodes[endId].label,24):"选择终点";
  const area=$("steps");
  area.replaceChildren();
  if(!selected) return;
  area.append(create("small","最多查找六步。箭头表示资料中的记录方向。关联路径不能证明因果或观点一致。"));
  if(!endId) return;
  const steps=shortest();
  if(!steps) area.append(create("p","当前范围没有找到路径，可调整日期或放宽关联类型。"));
  else if(!steps.length) area.append(create("p","起点与终点相同。"));
  else{
    area.append(rowButton(selected,()=>go(selected)));
    for(const s of steps) area.append(create("p",(s.rev?"↑ ":"↓ ")+s.rel+(s.weak?" · 仅为线索":"")),rowButton(s.id,()=>go(s.id)));
  }
}
function setMode(m) {
  mode=m;
  for(const b of $("modes").children) {
    b.setAttribute("aria-pressed",b.dataset.mode===mode);
    $(b.dataset.mode).classList.toggle("hidden",b.dataset.mode!==mode);
  }
  if(m==="map") drawMap();
  if(m==="links") drawLinks();
  if(m==="path") drawPath();
}
function go(id,remember=true,replace=false) {
  if(id && !visible.has(id)) return;
  if(remember && selected && selected!==id && visible.has(selected)) recent.push(selected);
  selected=id; endId="";
  $("back").disabled=!recent.length;
  if(id) {
    const target="#"+encodeURIComponent(id);
    if(location.hash!==target) {
      if(replace) history.replaceState(null,"",target);
      else location.hash=target;
    }
  }
  details();setMode("map");
  if(remember && window.innerWidth<=820) document.querySelector(".board").scrollIntoView();
}
$("launch").onclick=()=>openFinder("node");
$("finder").addEventListener("click",e=>{
  if (e.target!==$("finder")) return;
  const r=e.target.getBoundingClientRect();
  if(e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom) $("finder").close();
});
$("query").oninput=find;
$("query").onkeydown=e=>{
  if(e.key==="Enter"&&!e.isComposing){e.preventDefault(); $("results").querySelector("button")?.focus();}
};
$("back").onclick=()=>{if(recent.length) go(recent.pop(),false);};
$("relation").onchange=()=>drawLinks(false);
$("linkQuery").oninput=()=>drawLinks(false);
$("choose").onclick=()=>openFinder("target");
$("loose").onchange=drawPath;
for(const b of $("modes").children) b.onclick=()=>setMode(b.dataset.mode);
$("day").value=pretty(db.end);
if(db.end) $("day").max=pretty(db.end);
$("day").onchange=scope;
$("strict").checked=db.strict;
$("strict").disabled=db.strict;
$("strict").onchange=scope;
$("reset").onclick=()=>{$("strict").checked=db.strict;$("day").value=pretty(db.end);scope();};
document.addEventListener("keydown",event=>{
  if(event.key==="/"&&!$("finder").open&&!["INPUT","SELECT"].includes(event.target.tagName)){
    event.preventDefault();openFinder("node");
  }
});
mobile.addEventListener("change",()=>{if(mode==="map") drawMap();});
function fragment() {
  try{return decodeURIComponent(location.hash.slice(1));}catch{return "";}
}
window.addEventListener("hashchange",()=>{
  const id=fragment();
  if(id && selected!==id && visible.has(id)) go(id,false);
});
selected=fragment();
scope();
