(() => {
  "use strict";
  const {api,h,btn,field,select,input,table,panel,tag,fmt,pct,row,div,stack,register}=Desk;
  const sub=(...x)=>div("sub",...x),grid=(...x)=>div("lab-grid",...x);
  const fold=(label,node,open=false)=>h("details",{class:"lab-fold",open},h("summary",null,label),node);
  const card=(label,value,note)=>div("lab-fact",sub(label),h("b",null,value),sub(note));
  const link=(url,label)=>h("a",{href:url,target:"_blank",rel:"noopener noreferrer"},label);
  const num=v=>v==null?"—":v.toLocaleString("zh-CN",{maximumFractionDigits:6});
  const movement=v=>v==null?"不可比":pct(v);
  function download(r,ext){
    const json=ext==="json";
    const url=URL.createObjectURL(new Blob([json?JSON.stringify(r,null,2):r.markdown],
      {type:json?"application/json":"text/markdown;charset=utf-8"}));
    h("a",{href:url,download:r.symbol+"-"+r.day+"."+ext}).click();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
  }

  function disclosure(item,ref,open){
    const head="〔"+item.cite+"〕"+item.published+"　"+item.title+" · "+item.kind;
    return fold(head,stack(
      row(tag("截至 "+item.period),link(ref.url,"核对原件"),ref.index?link(ref.index,"提交时间"):null),
      table(["项目","单位",item.pair[0]||"无基期",item.pair[1],"变化"],
        item.metrics.map(x=>[x.label,x.unit,num(x.base),num(x.value),x.change])),
      item.derived?div("note",item.derived):null,
      div("",item.note),div("note caution",item.risk),
      sub("采集 "+ref.collected+" · 字段摘要 SHA-256　"+ref.sha256),
      ref.response_sha256?sub("原始响应 SHA-256　"+ref.response_sha256):null),open);
  }
  function archive(r){
    const age=r.age==null?"尚无经营数据":"最近经营期末距资料日 "+r.age+" 天";
    return panel("按披露日核对 · "+r.sources.length+" 份",stack(
      row(tag(r.status),sub(age),sub(r.method)),
      ...r.risks.filter(x=>!x.includes("〔")).map(x=>div("note caution",x)),
      r.counterexamples.length?div("note",h("b",null,"同一披露里，哪些指标走向相反？"),
        ...r.counterexamples.map(x=>div("",x)),sub("按各表基期复算，不据此推断因果。")):null,
      ...r.observations.map((x,i)=>disclosure(x,r.sources[x.cite-1],i===0)),
      sub("字段摘要用于校验本项目的结构化记录，只有另列的原始响应指纹可核对下载文件。")));
  }
  function simulated(r){
    const m=r.simulation;
    return panel("压力结果 · 自设情景",stack(
      sub(m.rule),div("lab-facts",
        card(m.bound,pct(m.units),"需求 "+pct(m.demand)+" · 供给 "+pct(m.supply)),
        card("收入指数",fmt(m.revenue),"原收入 100"),
        card("营业利润",fmt(m.operating),"基期 "+fmt(m.baseline)+" · 新每股 "+fmt(m.per_share)),
        card("每股营业利润与买价之比的变化",movement(m.relative),"维持原比值所需售价变化 "+movement(m.price_floor))),
      div("note caution",m.basis+"。"+m.note),
      m.relative==null?sub("基期或情景亏损时不计算比值变化。基期亏损或零交付时也不计算所需售价。"):null,
      sub("报告指纹　"+r.fingerprint),
      row(btn("导出 Markdown",()=>download(r,"md")),btn("导出 JSON",()=>download(r,"json")))));
  }
  register("sectors216",async ctx=>{
    const day=input(ctx.params.day||(ctx.demo?"2026-12-17":new Date().toISOString().slice(0,10)),{type:"date"});
    const strict=input("",{type:"checkbox",checked:ctx.params.strict===true||ctx.params.strict==="true"});
    const request=data=>api("sectors216.report",{day:day.value,strict:strict.checked,...data});
    const first=await request({q:ctx.params.q||"",sector:ctx.params.sector||""});
    const sector=select(Object.entries(first.topics).map(([k,t])=>[k,t.title]),first.sector);
    const code=select([]),controls=stack(),summary=stack(),evidence=stack(),result=stack(),state=sub("");
    let fields={},anchor,seq=0;
    function tickers(value=""){
      code.replaceChildren(h("option",{value:""},"全专题"),...first.topics[sector.value].codes.map(x=>h("option",{value:x},x)));
      code.value=value===sector.value?"":value;
    }
    tickers(first.symbol);
    function clearResult(){
      ++seq;
      result.replaceChildren();
      state.textContent="参数已变更，请重新测算";
    }
    function form(r){
      fields={};
      const m=r.simulation,items=r.observations.filter(x=>x.metrics.some(y=>y.label==="毛利率"));
      const knobs=Object.entries(m.fields).map(([k,label])=>{
        const el=input(m.inputs[k],{type:"number",min:label.low,max:label.high,step:"any",required:true});
        fields[k]=el;
        return field(label.label,el);
      });
      anchor=select([["","自设毛利率"],...items.map(x=>[x.key,x.title])],"");
      anchor.onchange=()=>{
        const ref=items.find(x=>x.key===anchor.value);
        fields.gross.disabled=!!ref;
        fields.gross.value=ref?ref.metrics.find(x=>x.label==="毛利率").value:m.fields.gross.default;
      };
      controls.replaceChildren(panel("从交付到每股经营结果",stack(
        sub(m.rule),sub("预填数值仅供演练。切换专题、对象、日期或时间模式会重置假设。"),
        grid(field("借用一份合并毛利率",anchor),...knobs),
        row(btn("重新测算",()=>run(false),"primary"),btn("重置假设",()=>run(true)),state))));
    }
    function render(r,reset){
      if(reset){
        summary.replaceChildren(panel(r.topic,stack(h("b",null,r.flow),sub(r.watch),div("note caution",r.counter))));
        evidence.replaceChildren(archive(r));
        form(r);
      }
      result.replaceChildren(simulated(r));
      state.textContent="已测算 · "+r.day;
    }
    async function run(reset){
      const n=++seq;
      result.replaceChildren();
      const params={sector:sector.value,q:code.value};
      if(reset){
        summary.replaceChildren();evidence.replaceChildren();controls.replaceChildren();
      }else{
        params.inputs={};params.anchor=anchor.value;
        for(const [key,el] of Object.entries(fields)){
          if(!el.reportValidity()){state.textContent="请检查参数范围";return}
          params.inputs[key]=el.valueAsNumber;
        }
      }
      state.textContent="核对中…";
      try{
        const r=await request(params);
        if(n===seq)render(r,reset);
      }catch(e){if(n===seq)state.textContent=e.message}
    }
    controls.addEventListener("input",clearResult);
    sector.onchange=()=>{tickers();run(true)};
    day.oninput=()=>{
      ++seq;for(const el of [summary,evidence,controls,result])el.replaceChildren();
    };
    day.onchange=code.onchange=strict.onchange=()=>run(true);
    const filters=panel("六大产业专题",stack(
      sub("从产能与订单追到交付、利润和股本。单家公司会同时列出其他专题中与它直接有关的披露。"),
      grid(field("产业专题",sector),field("披露对象",code),field("资料日",day)),
      row(field("严格日截点",strict),btn("重新核对",()=>run(true)))));
    render(first,true);
    return div("lab stack",filters,summary,evidence,controls,result);
  });
})();
