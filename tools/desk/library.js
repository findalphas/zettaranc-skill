(() => {
  "use strict";
  const {register, api, h, btn, field, select, input, panel, empty, tag, toast, confirm, replayTime, replayInput} = window.Desk;
  const box = (cls, ...content) => h("div", {className:cls}, ...content);
  const row = (...content) => box("row", ...content);
  const stack = (...content) => box("stack", ...content);
  const sub = (...content) => box("sub", ...content);
  const grid = (...content) => box("grid2", ...content);
  const note = (...content) => box("note", ...content);
  const area = (placeholder, maxLength) => h("textarea",{rows:4, placeholder, maxLength});
  const anchor = (label, href) => h("a",{href, target:"_blank", rel:"noopener noreferrer"},label);
  const day = text => text ? text.replace(/^(\d{4})(\d{2})(\d{2})$/, "$1-$2-$3") : "日期待核";
  const when = iso => replayTime(iso) || "时间待核";
  const fields = obj => Object.fromEntries(Object.entries(obj).map(([name,el])=>[name,el.value.trim()]));
  const modes = {inbox:"手工录入",live:"公开来源",demo:"离线演练"};
  const actions = {correct:"更正",disable:"撤回",restore:"恢复"};
  function source(url, label="来源") {
    if (!/^https?:\/\//i.test(url||"")) return null;
    try {
      const u=new URL(url);
      if (!u.hostname || u.username || u.password) return null;
      return anchor(label+" · "+u.hostname+" ↗",u.href);
    } catch { return null; }
  }
  function pages(result, run) {
    if (result.total<=20) return null;
    const n=result.offset;
    return row(n ? btn("上一页",()=>run(n-20),"small") : null,
      sub(Math.min(n+1,result.total)+" – "+Math.min(n+20,result.total)+" / "+result.total),
      n+20<result.total ? btn("下一页",()=>run(n+20),"small") : null);
  }
  function disclosure(label, content) {
    return h("details",{}, h("summary",{},label), content);
  }

  register("knowledge", async ctx => {
    const menu=box("tabs"), body=box("stack");
    const root=box("library stack",menu,body);
    const filters = {q:ctx.params?.q||"B2", kind:"", end:"", at:"", strict:false};
    let epoch=0;
    const modesAvailable=[["search","资料检索"],["queue","待核资料"]];
    if (!ctx.demo) modesAvailable.push(["history","版本管理"]);
    function menuState(tab) {
      menu.replaceChildren(...modesAvailable.map(([id,label])=>{
        const b=btn(label,()=>show(id),tab===id?"active":"");
        b.setAttribute("aria-pressed",String(tab===id));
        return b;
      }));
    }
    async function show(tab, params={}) {
      const request=++epoch;
      menuState(tab);
      body.replaceChildren(h("div",{role:"status",className:"note"},"正在核对本机资料…"));
      try {
        const result=await api("library."+({search:"query",queue:"queue",history:"versions"})[tab],
                                 tab==="search"? {...filters,...params}:params);
        if (request!==epoch) return;
        const render=tab==="search"?searchPage:tab==="queue"?queuePage:historyPage;
        body.replaceChildren(render(result,params));
      } catch (error) {
        if (request!==epoch) return;
        body.replaceChildren(empty("暂时无法显示资料",error.message,
          btn("清除筛选并重试",()=>{
            Object.assign(filters,{end:"",at:"",strict:false,kind:"",q:"B2"});
            return show(tab);
          })));
      }
    }

    function jump(q) {
      Object.assign(filters,{q,kind:""});
      return show("search");
    }
    function searchPage(result) {
      const key=input(filters.q,{placeholder:"术语、代码、日期或段号",maxLength:120});
      const type=select([["","全部类型"],...Object.entries(result.kinds)],filters.kind);
      const end=input(filters.end,{type:"date"});
      const at=replayInput("本机采纳截点 · 北京时间",filters.at,false);
      const strict=input("",{type:"checkbox"});
      strict.checked=filters.strict;
      const run=btn("检索",()=>{
        if (!key.value.trim()) return toast("请填写关键词");
        const cutoff=at.read();
        if (cutoff===null) return;
        if (strict.checked && !end.value && !cutoff) return toast("严格查证请先选择日期或时刻");
        if (cutoff && end.value>cutoff.substring(0,10)) return toast("截止日不能晚于采纳截点");
        Object.assign(filters,{q:key.value.trim(),kind:type.value,end:end.value,strict:strict.checked,at:cutoff});
        return show("search");
      },"primary");
      key.addEventListener("keydown",e=>{if (e.key==="Enter" && !e.isComposing) run.click();});
      const reset=btn("清除时间限制",()=>{
        Object.assign(filters,{end:"",at:"",strict:false});
        return show("search");
      },"small");
      const timed=!!result.end;
      const dateOptions=disclosure(timed?"资料截至 "+day(result.end)+" · 调整范围":"限定资料日期与证据范围",
        stack(row(field("资料截止日",end),ctx.demo?null:at.fields,
          h("label",{className:"row"},strict,"只看核实日期"),timed?reset:null),
          sub("按日期查询会隐藏全期术语和概念卡。",ctx.demo?"":"填写采纳截点可还原当时生效的增量。","调整后点击检索。")));
      dateOptions.open=timed;
      const head=panel("查找原段与出处",stack(
        box("lib-controls",field("检索词",key),field("资料类型",type),run),
        dateOptions,
        result.adoption?note(result.adoption):null),
        row(!timed?anchor("离线原文目录 ↗","/reader/pages/originals.html"):null,
          anchor("打开公开图谱 ↗","/reader/atlas.html")));
      if (!result.items.length) return stack(head,empty("当前范围没有匹配资料","试试 B2、队长、688981 或 20260415:W2，也可以放宽日期和类型限制。"));
      const list=box("lib-results",result.items.map(i=>{
        const b=btn(i.label,()=>show("search",{offset:result.offset, selected:i.id}),"quiet");
        b.classList.add("lib-match");
        b.setAttribute("aria-pressed",String(i.id===result.selected.id));
        b.replaceChildren(sub(i.kind+" · "+(i.cut?day(i.cut):i.id)),h("span",{},i.label));
        return b;
      }));
      const resultList=panel("匹配 "+result.total+" 项",stack(list,pages(result,offset=>show("search",{offset}))));
      const detail=renderDetail(result);
      return stack(head,box("lib-layout",resultList,detail));
    }
    function renderDetail(result) {
      const n=result.selected;
      const rows=stack(
        row(tag(n.layer,"info"),sub(n.id),n.origin?sub(n.origin):null,n.author?sub("整理 · "+n.author):null,
          n.day?sub("讨论 "+day(n.day)):null,n.cut?sub("资料日 "+day(n.cut)):null),
        h("p",{},n.detail),n.warning?note(n.warning):null,n.note && n.note!==n.warning?sub(n.note):null);
      const links=[source(n.link),source(n.source),source(n.site,"知识库"),source(n.git,"固定版本")].filter(Boolean);
      if (result.original) links.unshift(anchor("查离线原文与缺口 ↗",result.original));
      if (links.length) rows.append(row(...links));
      if (n.batch) rows.append(sub("采纳 "+when(n.imported_at)+" · 批次 "+n.batch));
      for (const s of n.receipts||[]) rows.append(sub("候选 "+s.candidate+" · 发现 "+when(s.discovered_at)+" · 审核 "+when(s.reviewed_at)));
      for (const r of n.rules||[]) {
        rows.append(disclosure(r.layer+" · "+r.id,stack(
          h("p",{},r.condition),note("失效与边界　"+r.failure),sub(r.reason),
          row(...r.refs.map(ref=>btn(ref,()=>jump(ref),"small"))))));
      }
      if (result.context.length) rows.append(disclosure("上下文",stack(...result.context.map(c=>row(btn(c.id,()=>jump(c.id),"small"),c.detail)))));
      if (result.related.length) {
        const around = result.related.map(i=> {
          const b=btn(i.label,()=>jump(i.id),"quiet");
          b.classList.add("lib-link");
          return box("lib-ref",sub((i.reverse?"← ":"→ ")+i.relation+(i.weak?" · 线索":"")),b);
        });
        rows.append(h("h3",{},"关联与反证 · "+result.linked),...around.slice(0,5));
        if (around.length>5) rows.append(disclosure("展开更多关联（"+(around.length-5)+"）",box("lib-more",around.slice(5))));
      }
      return panel(n.label,rows,result.in_public_graph?
        anchor("图谱定位 ↗","/reader/atlas.html#"+encodeURIComponent(n.id)):null);
    }

    function queuePage(result,params) {
      const historical=!!result.at;
      const target=stack();
      const fill = inputView => { target.replaceChildren(inputView); target.scrollIntoView({block:"nearest"}); };
      const cancel=()=>target.replaceChildren();
      async function collect(op,payload={}) {
        const outcome=await api("library."+op,payload);
        if (outcome.errors.length) toast("有来源未完成，详见本次记录");
        else toast(outcome.found?"本次发现 "+outcome.found+" 条候选":"未发现新候选，重复资料已跳过");
        return show("queue");
      }
      async function live() {
        if (await confirm("检查公开来源","本次联网检查 zknowledge.site、GitHub、Bing 和 Google 新闻的内置订阅及检索词。本机保存更新记录和待核线索，不上传个人笔记或持仓。","确认联网"))
          await collect("live",{confirmed:true});
      }
      const at=replayInput("截至 · 北京时间",params.at);
      const tools=ctx.demo ? btn("运行离线演练",()=>collect("demo"),"primary") :
        historical ? btn("返回当前待核",()=>show("queue")) :
        row(btn("录入线索",()=>fill(inbox(collect,cancel)),"primary"),btn("联网检查",live));
      const recent=result.latest.map(m=>stack(
        row(tag(modes[m.area]),sub(when(m.observed)),sub("发现 "+m.found+" 条 · 规则差异 "+m.counts.differences+" 条"),
          !ctx.demo&&m.observed?btn("按此时刻回看",()=>show("queue",{at:m.observed}),"small"):null),
        m.errors.length?disclosure("未完成 "+m.errors.length+" 项",stack(...m.errors.map(e=>sub(e)))):null));
      const head=panel("待核 "+result.total+" 条",stack(
        sub(ctx.demo?"演练只使用虚构资料，演练结果不能采纳。":
          historical?"截至 "+when(result.at)+"（北京）。仅展示当时待审线索，历史视图只读。":"请回看来源后再审核。评级反映资料可追溯程度，线索不会自动改变规则。"),
        ...recent,
        ctx.demo?null:disclosure("重放待核清单",row(at.fields,
          btn("重放",()=>{const cutoff=at.read();if(cutoff)return show("queue",{at:cutoff});})))),tools);
      const cards=result.items.map(r=>{
        const rows=stack(row(tag("评级 "+r.grade,r.grade==="C"?"warn":"info"),sub(r.reason)),
          row(sub(modes[r.area]+" · "+day(r.published)+" · "+r.status),sub(r.id),!ctx.demo?source(r.url,"原始地址"):null),
          r.summary?h("p",{},r.summary):sub("仅有标题，请核对全文"),
          ...r.rules.map(rule=>note(rule.verdict+" · "+rule.text+"　现行口径 "+rule.current)));
        if (r.references.length) rows.append(disclosure("核对相关观点与反证",stack(...r.references.map(e=>
          box("lib-ref",sub(e.ref+" · "+e.relation),stack(e.claim,sub("反证　"+e.counter)))))));
        return panel(r.title,rows,ctx.demo||historical ? null : btn("审核",()=>fill(review(r,cancel)),"primary"));
      });
      return stack(head,target,...cards,cards.length?pages(result,offset=>show("queue",{...params,offset})):
        empty("暂无待核资料",ctx.demo?"运行离线演练，观察同文去重和规则分歧。":"线上和手工线索分别留档，已处理的候选会移出待核清单。"));
    }
    function inbox(collect,cancel) {
      const title=input("",{maxLength:300}), url=input("",{type:"url",placeholder:"https://…"});
      const published=input("",{type:"date"}), summary=area("简述内容或与旧观点的分歧",800);
      return panel("录入线索",stack(grid(field("标题",title),field("资料日",published)),
        field("公开网页地址",url,"仅记录，不请求该网址。"),field("资料摘记",summary),
        row(btn("保存到待核",()=>{
          const data=fields({title,url,published,summary});
          if (Object.values(data).some(x=>!x)) return toast("请填写标题、日期、公开网址和摘记");
          return collect("inbox",data);
        },"primary"),btn("取消",cancel))));
    }
    function review(item,cancel) {
      const author=input(""), published=input(item.published?day(item.published):"",{type:"date"}), date=input("",{type:"date"});
      const text=area("用自己的话写出已核实内容，分段换行",10000);
      const reason=area("说明核实了哪些依据，或为什么不予采纳",500);
      const topic=input("",{placeholder:"如 volume"}),prior=input("",{placeholder:"如 volume.2"});
      const claim=input(""),condition=input(""),counter=input("");
      const relation=select(["提出","补充","修正","分歧","反例","失效","延续"].map(x=>[x,x]),"提出");
      const changes=disclosure("附加一条观点关系（可选）",stack(
        sub("关联摘要首段。填写主题即启用，除提出外须填前项编号。"),
        grid(field("主题标识",topic),field("关系",relation),field("前项编号",prior),field("判断",claim)),
        field("适用条件",condition),field("反面证据",counter)));
      async function preview(decision) {
        const accept=decision==="accept";
        const data={area:item.area, candidate:item.id, decision,reason:reason.value.trim()};
        if (!data.reason) return toast("请填写审核理由");
        if (accept) {
          Object.assign(data,fields({author,date,published,text}));
          if (!data.author||!data.text||!data.date||!data.published) return toast("请填写日期、整理者和原创摘要");
          if (!topic.value.trim() && [prior,claim,condition,counter].some(i=>i.value.trim()))
            return toast("请补充主题标识，或清空附加的观点关系");
          if (topic.value.trim()) Object.assign(data,fields({topic,prior,relation,claim,condition,counter}));
        }
        const reply=await api("library.approve",data), r=reply.preview;
        const label=accept?"采纳":"驳回";
        if (!await confirm("确认"+label+"这条资料",item.title+" · "+item.url+
            (accept?"\n"+r.status+" · "+r.version+"\n讨论 "+day(data.date)+" · 资料 "+day(data.published)+" · "+data.author+"\n"+data.text:"")+
            "\n理由　"+data.reason,"确认"+label)) return;
        await api("library.approve",{...data,expect:reply.expect});
        toast(accept?"已写入本机增量，版本管理可查看批次":"已记录驳回理由");
        await show("queue");
      }
      return panel("审核 · "+item.title,stack(row(source(item.url,"核查原文"),sub(item.id)),note(item.summary||"仅有标题"),
        field("审核理由",reason,"驳回只需填写理由。采纳时请完成以下核实。"),
        box("grid3",field("讨论日",date),field("资料日",published),field("整理者",author)),
        field("原创摘要",text),changes,row(btn("预览采纳",()=>preview("accept"),"primary"),
          btn("预览驳回",()=>preview("reject"),"danger"),btn("取消",cancel))));
    }

    function historyPage(result,params) {
      const at=replayInput("采纳截点 · 北京时间",params.at);
      const replay=stamp=>stamp?btn("按此时刻回看",()=>show("history",{at:stamp}),"small"):null;
      const history=!!result.at;
      const head=panel("采纳版本",stack(
        row(at.fields,btn("重放",()=>{const cutoff=at.read();if(cutoff)return show("history",{at:cutoff});},"primary"),
          history?btn("返回当前版本",()=>show("history")):null),
        sub("按采纳或操作时刻回看可保留小数秒。手填时留空小数秒表示整秒。"),
        history?note(result.note):sub("撤回和恢复按整批执行。更正前先采纳替代稿，原件和变更历史保留在本机。")));
      const batches=result.batches.map(b=>{
        const rows=stack(row(sub("采纳 "+when(b.imported_at)+" · "+b.batch),replay(b.imported_at)),
          b.replacement?sub("替代批次 "+b.replacement):null);
        for (const id of b.versions) {
          const link=btn("查阅",()=>{
            Object.assign(filters,{end:"",strict:false,at:params.at||""});
            return jump(id);
          },"small");
          rows.append(row(tag(id),result.titles[id]||"原稿",b.active?link:null));
        }
        if (!history) rows.append(disclosure("管理批次",adjust(b,result.batches)));
        return panel(result.titles[b.versions[0]]||b.batch,rows,
          tag(b.active?"生效":b.excluded?"依赖不足":"已停用",b.active?"good":"warn"));
      });
      const log=result.events.slice().reverse().map(e=>box("list-row",stack(
        row(tag(actions[e.action]),when(e.utc),sub(e.batch),replay(e.utc)),e.reason,e.replacement?sub("替代 "+e.replacement):null)));
      return stack(head,...batches,batches.length?null:empty("没有匹配的批次","在待核资料中采纳原创摘要后，即可按采纳时刻查询。"),
        log.length?panel("操作记录",stack(...log)):null);
    }
    function adjust(batch,all) {
      const alternatives=all.filter(b=>b.active && b.batch!==batch.batch);
      const replacement=select([["","选择已采纳的更正版"],...alternatives.map(b=>[b.batch,b.batch+" · "+b.versions[0]])],"");
      const reason=input("",{maxLength:500});
      async function run(change) {
        const data={change,batch:batch.batch,reason:reason.value.trim()};
        if (!data.reason) return toast("请填写操作原因");
        if (change==="correct") {
          data.replacement=replacement.value;
          if (!data.replacement) return toast("请选择替代批次");
        }
        const reply=await api("library.change",data);
        const label=actions[change];
        if (!await confirm("确认整批"+label,reply.preview.versions.join("、")+
          (data.replacement?"\n替代批次　"+data.replacement:"")+
          (change==="restore"&&batch.replacement?"\n恢复后替代稿也将保留。":"")+
          "\n原因　"+data.reason,"确认"+label)) return;
        await api("library.change",{...data,expect:reply.expect});
        toast("已"+label+"，原稿保留");
        await show("history");
      }
      return stack(field("操作原因",reason),
        batch.active&&alternatives.length?field("更正时指定替代稿",replacement):null,
        row(batch.active?btn("预览撤回",()=>run("disable"),"danger"):btn("预览恢复",()=>run("restore"),"primary"),
          batch.active&&alternatives.length?btn("预览更正",()=>run("correct")):null));
    }
    await show(ctx.params?.tab==="queue"?"queue":"search");
    return root;
  });
})();
