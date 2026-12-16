(() => {
  "use strict";
  const {register,api,h,btn,input,field,select,panel,tag,icon,toast,confirm,div,row,stack,plain,empty,fmt}=window.Desk;
  const {sub,bold,details,short,local,time,downloads,verifierBox}=window.Desk.reportTools;
  const kinds={decision:"事前判断",review:"复盘",proposal:"实验提案"};
  const status={open:"待复盘",failed:"判断失败",hit:"符合预期",mixed:"部分符合",untriggered:"未触发"};
  const causes={judgment:"判断",execution:"执行",environment:"环境",mixed:"多项共同影响",uncertain:"证据不足"};
  const modes={live:"当日登记",replay:"事后补录",demo:"模拟记录"};
  const inputs={manual:"手工材料",note:"纪要原段",report:"研究报告"};
  const badge=s=>tag(status[s],({failed:"bad",hit:"good",open:"info",mixed:"warn"})[s]);
  const signed=x=>(x>0?"+":"")+fmt(x,3);
  const stamp=v=>time(v).slice(0,19).replace(" ","T");
  const note=(label,value)=>div("jr-pair",sub(label),div("jr-text",value));
  const legend="判断项为按计划收益减同期基准，执行项为实际减按计划，环境项为同期基准。分解只供核对，不能证明因果关系。";
  const itemName=item=>item.symbol+" · "+item.title;
  const when={decision:"decided",review:"reviewed",proposal:"proposed"};
  const formHeads={decision:"新建判断",review:"追加复盘",proposal:"提出实验"};

  function material(source) {
    const name=source.kind==="note"?
      h("a",{href:"/reader/pages/"+source.note+".html#"+source.anchor,target:"_blank",rel:"noopener"},
        source.note+" · "+source.anchor+" ↗"):null;
    return div("jr-material",
      row(tag(inputs[source.kind]),bold(source.title),name),
      sub("来源 ",source.source,"　可用 · 北京 ",time(source.known)),
      div("jr-text jr-quote",source.text),
      details("核对材料指纹",sub("证据 SHA-256"),h("code",null,source.sha256),
        source.fingerprint?sub("报告 V",source.version,"　",source.demo?"模拟研究":"个人研究",
          "　结果 ",short(source.fingerprint),"　批次 ",short(source.revision)):null));
  }

  function original(p) {
    return stack(
      div("jr-main",sub("原判断 · ",p.rule),h("h3",null,p.judgment)),
      div("grid2",note("当时环境",p.environment),note("核心假设",p.assumption),
        note("观察条件",p.observe),note("执行计划",p.plan)),
      div("grid2 jr-counter",note("反证",p.counter),note("失效条件",p.invalidation))
    );
  }

  function effects(p) {
    const a=p.attribution;
    const cols=[["judgment","判断"],["execution","执行"],["environment","环境"]];
    return stack(
      div("jr-main",row(badge(p.status),bold("自评主因 · "+causes[p.primary])),div("jr-text",p.outcome)),
      div("grid2",note("实际执行",p.execution),note("与计划的差异",p.deviation)),
      div("jr-why",cols.map(([key,label])=>div("jr-effect",
        row(bold(label),p.primary===key?tag("主因","warn"):null,a?sub(signed(a[key])+" 个百分点"):null),
        div("jr-text",p[key+"_effect"])))),
      p.returns?div("note",
        row("同区间收益",bold("按计划 "+signed(p.returns.planned)+"%"),"同期基准 "+signed(p.returns.benchmark)+"%",
          bold("实际 "+signed(p.returns.actual)+"%")),
        sub(legend)):sub("未登记完整的同期收益，仅保留文字归因。")
    );
  }

  function proposal(p) {
    return stack(row(tag("实验限定","warn"),sub("依据第 ",p.review_seq," 条记录　",short(p.review_hash))),
      note("拟议修改",p.change),note("对应反证",p.rationale),
      div("grid2",note("实验设计",p.test),note("否决条件",p.reject)));
  }

  function snapshot(kind,p) {
    if(kind==="decision") return original(p);
    if(kind==="review") return effects(p);
    return proposal(p);
  }

  function chronology(report,restore) {
    return div("jr-steps",report.events.map((e,i)=>{
      const eventName=(i+1)+" · "+kinds[e.kind];
      const label=[row(bold(eventName),e.kind==="review"?badge(e.payload.status):null),sub(time(e.recorded))];
      const current=i===report.events.length-1;
      if(current) return div("jr-step jr-current",label,sub("当前可见末条"));
      const b=btn([...label,plain(i===0?"仅看事前":"复原至此","jr-link")],()=>restore(e.recorded),"jr-step");
      b.setAttribute("aria-label",i===0?"仅看事前":"复原至第 "+e.seq+" 条记录");
      return b;
    }));
  }

  function evidence(report,verifier) {
    return stack(
      row(tag("V"+report.version),sub("可见末条 ",short(report.head),"　计算结果 ",short(report.fingerprint))),
      downloads("journal",report.id,report,verifier),verifier,
      sub("导出仅含当前截点内的完整日志和冻结材料。个人报告请留在本机。复核需原项目版本与原始日志。"),
      details("阅读中文报告",h("pre",null,report.markdown)),
      report.events.map(e=>div("jr-event",
        row(bold("第 "+e.seq+" 条 · "+kinds[e.kind]),sub("记录于 ",time(e.recorded))),
        details("查验记录链",sub("前一条"),h("code",null,e.previous||"首条"),sub("本条 SHA-256"),h("code",null,e.sha256)),
        e.payload.evidence?.map(material)))
    );
  }

  function story(report,restore,edit) {
    const info=report.item,first=report.events[0],p=first.payload;
    const reviews=report.events.filter(e=>e.kind==="review").reverse();
    const proposals=report.events.filter(e=>e.kind==="proposal").reverse();
    const verifier=verifierBox("journal","决策日志");
    const replay=info.mode==="replay"?div("note caution","跨日补录，只供回看。所填判断时刻和实际保存时刻分别保留。"):null;
    const action=kind=>edit?btn(formHeads[kind],()=>edit(kind,report),kind==="review"?"primary":""):null;
    const entry=e=>div("jr-event",
      div("row between",row(bold("第 "+e.seq+" 条 · "+kinds[e.kind]),sub("填写时间 ",time(e.payload[when[e.kind]]))),
        sub("本机登记 ",time(e.recorded))),
      snapshot(e.kind,e.payload),
      e.payload.evidence?details("当次证据 · "+e.payload.evidence.length+" 项",e.payload.evidence.map(material)):null);
    function decision() {
      const latest=reviews[0];
      return stack(
        sub("判断于 ",time(p.decided),"　首次保存 ",time(first.recorded),"　V",p.project_version,"　",short(first.sha256)),
        original(p),
        details("判断时的证据 · "+p.evidence.length+" 项",p.evidence.map(material)),
        latest?div("jr-summary",row(bold("最近一次复盘"),badge(info.status),sub("自评主因 · "+causes[info.primary]),
          btn("查看归因",()=>show(1),"small")),div("jr-text",latest.payload.outcome)):
          sub("此截点尚无复盘记录。原判断和证据已冻结。")
      );
    }
    const views=[
      ["判断复原",decision],
      ["复盘归因",()=>stack(note("原执行计划",p.plan),sub("按登记时间倒序展示。结果和主因由填写者判定。"),
        reviews.length?reviews.map(entry):div("note","当前截点内未见复盘。"))],
      ["实验提案",()=>stack(div("note","提案绑定提交时的最近一条复盘。仅用于设计实验，不会修改原判断、正式规则或交易。"),
        proposals.length?proposals.map(entry):sub(reviews.length?"暂无提案。":"先完成一次复盘，再讨论修订。"))],
      ["证据与导出",()=>evidence(report,verifier)]
    ];
    const buttons=views.map(([title],i)=>btn(title,()=>show(i)));
    const body=div("jr-body");
    function show(i) {
      buttons.forEach((b,j)=>{
        b.classList.toggle("active",i===j);
        b.setAttribute("aria-pressed",String(i===j));
      });
      body.replaceChildren(views[i][1]());
      if(buttons[i].isConnected) buttons[i].focus({preventScroll:true});
    }
    show(0);
    return panel(itemName(info),[
      div("row between",row(sub(info.id),tag(modes[info.mode]),badge(info.status),sub("时间均为北京时间")),
        edit?row(action("review"),reviews.length?action("proposal"):null):null),
      replay,chronology(report,restore),div("tabs",buttons),body,
      report.warnings.length?div("note caution",details("复盘说明 · "+report.warnings.length,
        h("ul",null,report.warnings.map(w=>h("li",null,w))))):null
    ],tag("原判断只读","info"));
  }

  const writing=(name,opts={})=>h("textarea",{id:"journal-"+name,rows:2,maxLength:1000,required:true,...opts});
  const single=(name,opts={})=>input("",{id:"journal-"+name,type:"text",required:true,autocomplete:"off",...opts});
  const datetime=(name,value)=>single(name,{type:"datetime-local",step:1,value});
  const choice=(name,labels)=>select([["","请选择"],...Object.entries(labels)],"",{id:"journal-"+name,required:true});

  function materials(timestamp,changed) {
    const host=div("stack"),parts=[];
    let seq=0;
    const add=btn([icon("plus"),"添加证据"],()=>{append();changed()},"small");
    function sync() {
      add.disabled=parts.length>=8;
      parts.forEach((part,i)=>{part.heading.textContent="证据 "+(i+1);part.remove.disabled=parts.length===1});
    }
    function append() {
      const key="ev"+(++seq)+"-";
      const heading=h("h3");
      const kind=select(Object.entries(inputs),"manual",{id:"journal-"+key+"kind","aria-label":"证据类别"});
      const detail=div("stack");
      const title=single(key+"title",{maxLength:120,placeholder:"如 当日收盘观察"});
      const source=single(key+"source",{maxLength:512,placeholder:"填写资料出处"});
      const known=datetime(key+"known",timestamp.value);
      const text=writing(key+"text",{maxLength:4000,placeholder:"记录当时能看到的具体材料，避免写入账号或联系方式。"});
      const note=single(key+"note",{placeholder:"如 20250105",maxLength:8,pattern:"[0-9]{8}"});
      const anchor=single(key+"anchor",{placeholder:"如 L153",pattern:"[LW][0-9]+"});
      const file=single(key+"file",{type:"file",accept:".json,application/json"});
      function render() {
        if(kind.value==="manual") {
          detail.replaceChildren(div("grid2",field("材料标题",title),field("材料可用时间 · 北京",known)),
            field("来源",source),field("材料内容",text));
        } else if(kind.value==="note") {
          detail.replaceChildren(div("grid2",field("纪要日期",note),field("原段号",anchor)),
            sub("按公开纪要中的八位日期与段号查找。仅收录当时可见的材料。"));
        } else {
          detail.replaceChildren(field("个人研究报告 JSON",file),
            sub("选择从工作台导出的个人研究原始文件。请保留对应的本机资料批次，不能混入模拟报告。"));
        }
      }
      async function read() {
        if(kind.value==="manual") return {kind:"manual",title:title.value.trim(),source:source.value.trim(),
          known:local(known.value),text:text.value.trim()};
        if(kind.value==="note") return {kind:"note",note:note.value.trim(),anchor:anchor.value.trim()};
        const selected=file.files[0];
        if(!selected||selected.size>6*1024*1024) throw new Error("请选择 6 MiB 以内的原始研究报告。");
        try {
          return {kind:"report",report_text:new TextDecoder("utf-8",{fatal:true}).decode(await selected.arrayBuffer())};
        } catch {throw new Error("无法读取报告，请检查 UTF-8 文件。")}
      }
      kind.onchange=()=>{render();changed()};
      render();
      const remove=btn("移除",()=>{
        parts.splice(parts.indexOf(part),1);box.remove();sync();changed();
      },"small");
      const box=div("jr-editor-proof",div("row between",heading,row(kind,remove)),detail);
      const part={remove,heading,read};
      parts.push(part);host.append(box);sync();
    }
    append();
    return {node:stack(host,row(add,sub("至少 1 项，最多 8 项。冻结后保留原内容和指纹。"))),
      read:()=>Promise.all(parts.map(p=>p.read()))};
  }

  // 个人日志暂存于当前弹窗，预览后有任何改动都必须重新核对。
  function editor(root,kind,report,done) {
    const creating=kind==="decision",reviewing=kind==="review";
    const contents=h("form",{class:"stack",autocomplete:"off",onSubmit:ev=>ev.preventDefault()});
    const title=formHeads[kind],key=when[kind],fields={};
    const dialog=h("dialog",{class:"jr-editor","aria-label":title});
    const issue=div("note caution");issue.setAttribute("role","alert");issue.hidden=true;
    const preview=div("stack");
    const id=single("id",{pattern:"[A-Z][A-Z0-9\\-]{0,39}",maxLength:40,placeholder:"如 CASE-01"});
    const firstSlot=report?new Date(report.item.updated).getTime()+1000:0;
    const timestamp=datetime(key,stamp(Math.max(Date.now(),firstSlot)));
    function control(name,label,hint,ctl=writing(name)) {
      fields[name]=ctl;
      return field(label,ctl,hint);
    }
    const personal=report?.item;
    const whenLabel=({decision:"判断时刻",review:"复盘时刻",proposal:"提案时刻"})[kind];
    const header=div("grid2",creating?field("日志编号",id,"以大写字母开头，可用数字和短横线"):
      note("原判断",personal.id+" · "+itemName(personal)),field(whenLabel+" · 北京时间",timestamp));
    const intro=creating?"原判断与证据在确认后设为只读。跨日登记会标明补录。":
      reviewing?"追加一条独立复盘，保留原判断和此前记录。":"提案只进入实验，不改变正式规则。";
    contents.append(header);
    const prices=["planned","actual","benchmark"].map(name=>
      single(name,{type:"number",required:false,min:-100,max:1000000,step:"any",placeholder:"如 -3.2"}));
    if(creating) {
      contents.append(div("grid2",control("symbol","证券代码",null,single("symbol",{placeholder:"如 000001.SZ"})),
        control("title","判断标题",null,single("title",{maxLength:80}))),
        control("rule","规则与版本",null,single("rule",{maxLength:120,placeholder:"填写所采用的规则及其版本"})),
        div("grid2",control("judgment","原判断"),control("environment","当时环境"),control("assumption","核心假设"),
          control("observe","观察条件"),control("counter","反证"),control("invalidation","失效条件")),
        control("plan","执行计划"));
    } else if(reviewing) {
      contents.append(div("note",note("原执行计划",report.events[0].payload.plan)),
        div("grid2",control("status","复盘结果",null,choice("status",Object.fromEntries(Object.entries(status).filter(([k])=>k!=="open")))),
          control("primary","自评主因",null,choice("primary",causes)),
          control("execution","实际执行"),control("deviation","与计划的差异")),
        control("outcome","实际结果"),div("grid3",control("judgment_effect","判断影响"),
          control("execution_effect","执行影响"),control("environment_effect","环境影响")),
        h("h3",null,"同期收益 · 可选"),sub("请同时填写三项或全部留空。输入 −3 表示 −3%。"),
        div("grid3",prices.map((c,i)=>field(["按计划收益 (%)","实际收益 (%)","同期基准 (%)"][i],c))),sub(legend));
    } else {
      const latest=report.events.filter(e=>e.kind==="review").pop();
      contents.append(div("note",note("绑定第 "+latest.seq+" 条复盘",latest.payload.outcome)),
        control("change","拟议修改"),control("rationale","对应反证"),
        control("test","实验设计"),control("reject","否决条件"));
    }
    const proof=kind==="proposal"?null:materials(timestamp,invalidate);
    if(proof) contents.append(h("h3",null,"材料与出处"),proof.node);
    let seq=0,dirty=false,saving=false;
    function invalidate() {
      seq++;dirty=true;preview.replaceChildren();issue.hidden=true;
    }
    function warn(message) {issue.textContent=message;issue.hidden=false;issue.scrollIntoView({block:"nearest"})}
    async function prepare() {
      preview.replaceChildren();issue.hidden=true;
      if(!contents.reportValidity()) return;
      const serial=++seq;
      const valid=()=>dialog.isConnected&&dialog.open&&serial===seq;
      try {
        const payload={[key]:local(timestamp.value)};
        for(const [name,ctl] of Object.entries(fields)) payload[name]=ctl.value.trim();
        if(reviewing) {
          if(prices.some(c=>c.value)) {
            if(prices.some(c=>!c.value)) return warn("请补齐三项同期收益，或全部留空。");
            payload.returns={planned:+prices[0].value,actual:+prices[1].value,benchmark:+prices[2].value};
          } else payload.returns=null;
        }
        const data={id:creating?id.value.trim():personal.id,kind,expected:report?.head||"",payload};
        if(proof) payload.evidence=await proof.read();
        if(!valid()) return;
        const result=await api("journal.preview",data);
        if(!valid()) return;
        const write=btn("确认保存",async()=>{
          if(!valid()||saving) return;
          if(!await confirm("保存到本机",data.id+" · "+title+"\n保存后只能追加，无法改写原记录。","保存记录")||!valid())return;
          saving=true;
          contents.inert=true;
          let saved;
          try {
            saved=await api("journal.save",{...data,confirmed:true,token:result.token});
          } catch(error) {
            if(valid()) {invalidate();warn(error.message+" 请核对记录并重新预览。")}
          } finally {
            saving=false;
            contents.inert=false;
          }
          if(!saved||!valid()) return;
          dialog.close();toast("已在本机保存第 "+saved.seq+" 条记录。");
          await done(saved.id);
        },"primary");
        const p=result.payload;
        preview.replaceChildren(div("jr-preview",h("h3",null,"保存前核对 · "+data.id),
          row(creating?bold(itemName(p)):null,sub(whenLabel," · 北京 ",time(p[key]))),
          snapshot(kind,p),p.evidence?.map(material),
          result.warnings.length?div("note caution",h("ul",null,result.warnings.map(w=>h("li",null,w)))):null,
          row(write,sub("修改任一输入后需重新预览。"))));
        write.focus();
      } catch(error) {if(valid()) warn(error.message)}
    }
    async function cancel() {
      if(saving) return;
      if(!dirty||await confirm("放弃这次编辑？","未保存的输入将被清除。","放弃编辑")) dialog.close();
    }
    contents.oninput=invalidate;
    contents.onchange=invalidate;
    contents.append(row(btn("预览记录",prepare,"primary"),btn("取消编辑",cancel)),issue);
    dialog.append(div("jr-heading",h("h2",null,title),tag("仅限本机","info")),
      div("note",intro+" 请先预览并核实证据。未保存的输入仅保留在此窗口。"),contents,preview);
    dialog.oncancel=ev=>{ev.preventDefault();cancel()};
    dialog.onclose=()=>dialog.remove();
    root.append(dialog);
    dialog.showModal();
  }

  function summary(s) {
    const stat=(label,n,caption)=>div("jr-stat",sub(label),bold(n),sub(caption));
    return stack(div("jr-stats",
      stat("当前日志",s.total,"已复盘 "+(s.total-s.open)+" 条"),
      stat("待复盘",s.open,"未触发 "+s.untriggered+" 条"),
      stat("判断失败",s.failed,"符合预期 "+s.hit+" · 部分符合 "+s.mixed),
      stat("实验提案",s.proposals,"不改写正式规则")),
      row(sub("当时可见的末次复盘主因"),Object.entries(causes).map(([k,label])=>tag(label+" "+s.causes[k],
        s.causes[k]?"info":""))));
  }

  register("journal",async ctx=>{
    const root=div("journal report-page stack");
    const cutoff=input("",{type:"datetime-local",id:"journal-at",step:1});
    const view=div("stack"),message=div("sub");
    message.setAttribute("role","status");
    const search=input("",{id:"journal-query",placeholder:"代码、标题、环境或判断",type:"search",autocomplete:"off",
      "aria-label":"检索日志"});
    const state=select([["","全部状态"],...Object.entries(status)],"",{id:"journal-state","aria-label":"按结果筛选"});
    const cause=select([["","全部主因"],...Object.entries(causes)],"",{id:"journal-cause","aria-label":"按主因筛选"});
    const reader=div("jr-reader"),list=div("jr-list"),count=sub();
    const reset=btn("清除筛选",()=>{clear();return filter()},"small");
    const chooseAt=btn("按时点回看",async()=>{
      if(!cutoff.reportValidity()) return;
      // 时间控件只能显示到秒。时间轴带来的微秒在用户编辑前原样保留。
      return load(manual?(cutoff.value?local(cutoff.value):""):at,selected);
    });
    const latest=btn("查看最新",()=>load("",selected));
    const create=ctx.demo?null:btn([icon("plus",16),"新建判断"],()=>edit("decision"),"primary");
    let serial=0,active=0,selected="",records=[],at="",manual=false;
    const toolbar=panel("本机决策日志",[
      div("jr-date",field("登记截止 · 北京时间",cutoff),row(chooseAt,latest),message)
    ],[tag(ctx.demo?"模拟只读":"个人研究",ctx.demo?"info":"good"),create]);
    root.append(toolbar,view);
    const edit=(kind,report)=>editor(root,kind,report,id=>load("",id));
    function clear() {search.value="";state.value="";cause.value=""}
    function pending() {
      serial++;active++;view.replaceChildren();if(create) create.disabled=true;
    }
    cutoff.oninput=()=>{manual=true;pending();message.textContent="截止已变更，请重新回看或查看最新。"};
    cutoff.onkeydown=ev=>{if(ev.key==="Enter") chooseAt.click()};
    async function load(instant,prefer) {
      pending();
      const current=serial;
      at=instant;manual=false;
      cutoff.value=at?stamp(at):"";
      message.textContent="正在核对登记时间和记录链…";
      let res;
      try {res=await api("journal.list",{at})}
      catch(e) {if(serial===current)message.textContent=e.message;return}
      if(current!==serial) return;
      clear();
      at=res.at;
      cutoff.value=at?stamp(at):"";
      message.textContent=at?"回看至 "+time(at)+"，仅供查阅。":"当前展示全部可见记录，留空可查看最新。";
      if(create) create.disabled=!!at;
      records=res.items;
      selected=prefer||(ctx.demo?"FAIL-01":"");
      view.append(panel("",summary(res.summary)));
      if(res.errors?.length) {
        view.append(div("note caution",bold("有 "+res.errors.length+" 份异常日志未计入，请核对备份。"),
          h("ul",null,res.errors.map(x=>h("li",null,x.id+" · "+x.message)))));
      }
      if(!records.length) {
        view.append(empty(at?"这个时点还没有可见记录":"暂无可读日志",
          at?"切换至最新或选择更晚的截止时刻。":"用「新建判断」保存假设、失效条件和证据。个人资料留在本机，请定期备份。",
          null),panel("复核报告",verifierBox("journal","决策日志")));
        return;
      }
      const menu=panel("决策目录",[search,div("jr-filters",state,cause),div("row between",count,reset),list]);
      view.append(div("jr-layout",menu,reader));
      await filter();
    }
    function filter() {
      const q=search.value.trim().toLocaleLowerCase();
      const matches=records.filter(item=>(!state.value||state.value===item.status)&&(!cause.value||item.primary===cause.value)
        &&[item.id,item.symbol,item.title,item.judgment,item.environment].some(t=>t.toLocaleLowerCase().includes(q)));
      count.textContent=matches.length+" / "+records.length+" 条";
      list.replaceChildren();
      if(!matches.length) {
        active++;
        reader.replaceChildren(empty("没有符合条件的判断","请检查检索词或清除筛选条件。"));
        return;
      }
      if(!matches.some(x=>x.id===selected)) selected=matches[0].id;
      for(const item of matches) {
        const b=btn([div("row between",bold(item.symbol),badge(item.status)),
          div("jr-title",item.title),sub(item.id," · ",time(item.updated).slice(0,10))],()=>show(item,true),"jr-choice");
        b.dataset.id=item.id;
        list.append(b);
      }
      return show(matches.find(x=>x.id===selected),false);
    }
    async function show(item,focus) {
      const step=++active;
      selected=item.id;
      list.querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.id===selected)));
      reader.replaceChildren(sub("正在还原记录…"));
      try {
        const r=await api("journal.run",{id:selected,at});
        if(step!==active) return;
        if(r.head!==item.head) {
          reader.replaceChildren(div("note caution","另一窗口已追加记录。请查看最新后继续。"));return;
        }
        reader.replaceChildren(story(r,instant=>load(instant,item.id),ctx.demo||at?null:edit));
        if(focus&&window.innerWidth<=760) reader.scrollIntoView({block:"start"});
      } catch(e) {
        if(step===active)reader.replaceChildren(div("note caution",e.message));
      }
    }
    search.oninput=filter;state.onchange=filter;cause.onchange=filter;
    search.onkeydown=ev=>{if(ev.key==="Enter"&&!ev.isComposing)list.querySelector("button")?.click()};
    await load("");
    return root;
  });
})();
