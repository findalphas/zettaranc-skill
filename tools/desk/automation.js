(() => {
  "use strict";
  const {register,api,h,btn,field,select,input,panel,tag,toast,confirm,go,icon,row,
    div,stack,plain,switchMode} = window.Desk;
  const kinds={close:"收盘复盘",knowledge:"知识检查",update:"资料更新",backup:"运行数据备份",vault:"原始资料备份"};
  const modes={csv:"导入的 CSV",cache:"本地行情缓存",live:"联网获取行情"};
  const markets={CN:"沪深",HK:"香港",US:"美国",KR:"韩国"};
  const glyphs={close:"reports",knowledge:"knowledge",update:"refresh",backup:"down",vault:"down"};
  const states={
    running:["执行中","info"],success:["已完成","good"],retry:["等待重试","warn"],
    failed:["执行失败","bad"],blocked:["条件不符","bad"],missed:["已过窗口","warn"],
    rest:["休市跳过",""],calendar_unknown:["日历待核","warn"],early:["尚未到时",""],
    busy:["正在处理","info"],duplicate:["重复跳过",""],waiting:["等待执行",""],
    due:["执行窗口内","good"],paused:["已暂停",""]
  };
  const sub=(...nodes)=>div("sub",...nodes);
  const bold=text=>h("strong",null,text);
  const formatters=new Map();
  const flag=key=>tag(...(states[key]||[key||"未记录",""]));
  const retries=n=>n ? "最多重试 "+n+" 次" : "不重试";
  const label=plan=>plan.label||kinds[plan.job.kind];
  const current=(plans,job)=>plans.find(p=>p.job.kind===job.kind&&p.job.pool===job.pool);
  const scope=plan=>plan.network.length ? plan.network.join("、") : "仅访问本机";
  function stamp(value,zone="Asia/Shanghai") {
    if(!value) return "未排定";
    if(!/[+-]\d{2}:\d{2}$|Z$/.test(value)) return value.replace("T"," ");
    if(!formatters.has(zone)) formatters.set(zone,new Intl.DateTimeFormat("sv-SE",{timeZone:zone,
      year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}));
    return formatters.get(zone).format(new Date(value));
  }
  function effects(job) {
    if(job.kind==="knowledge") return "联网检查已配置的公开知识来源，仅保留待核结果。";
    if(job.kind==="update") return "扫描本机 local/automation/inbox 来稿，生成待核差异，不自动采纳。";
    if(job.kind==="backup") return "复制并校验 local 运行数据。备份未加密，可能含持仓和私人笔记。保存在 local 以外的原始资料需另行备份。";
    if(job.kind==="vault") return "单独备份原始资料库，与 local 运行数据分开。副本未加密，执行时校验完整性，同一版本不重复复制。更换任一目录须重新确认。";
    return job.mode==="live" ? "执行时向行情源请求标的、基准与行业代码，生成本地复盘。":
      "只读"+modes[job.mode]+"并生成本地复盘。缺少行情时不自动联网补齐。";
  }
  function message(plan) {
    const all=[plan.blocked,plan.slot.reason,...(plan.warnings||[])].filter(Boolean);
    const notes=[...new Set(all)];
    return notes.length ? div("note caution",notes.map(text=>div("",text))) : null;
  }
  function schedule(plan,preview=false) {
    const {slot,job,last}=plan;
    const when=slot.next;
    const retry=!preview&&job.active&&last?.status==="retry"&&when&&Date.parse(last.retry_at)===Date.parse(when);
    const zone=slot.zone||"Asia/Shanghai";
    const local=when&&stamp(slot.local||when,zone);
    const title=plan.blocked ? "暂缓执行" : preview||!job.active ? "若启用 · 北京" :
      retry ? "下次重试 · 北京" : "下次触发 · 北京";
    return div("auto-cell",sub(title),
      bold(stamp(when)),
      sub(zone,local?" · "+local:""));
  }
  function latest(event) {
    if(!event) return sub("尚无运行记录");
    return div("auto-cell",row(flag(event.status),sub(stamp(event.at))),sub(event.message));
  }

  function logs(snapshot) {
    const rows=[...snapshot.logs].sort((a,b)=>Date.parse(b.at)-Date.parse(a.at));
    const names=new Map(snapshot.jobs.map(p=>[p.job.id,label(p)]));
    for(const e of rows) if(!names.has(e.id)) names.set(e.id,kinds[e.kind]+" · "+e.id);
    const task=select([["","全部任务"],...names],"",{"aria-label":"按任务筛选日志"});
    const status=select([["","全部结果"],...[...new Set(rows.map(e=>e.status))].map(k=>[k,states[k]?.[0]||k])],
      "",{"aria-label":"按结果筛选日志"});
    const list=div("auto-log");
    const limit=10;
    function draw(start=0) {
      const items=rows.filter(e=>(!task.value||task.value===e.id)&&(!status.value||status.value===e.status));
      if(!items.length) return list.replaceChildren(sub(rows.length?"没有符合筛选条件的记录。":"暂无记录。启用后可在此核对执行、重试与跳过原因。"));
      list.replaceChildren(...items.slice(start,start+limit).map(e=>
        div("auto-entry",div("",bold(names.get(e.id)),sub(stamp(e.at))),
          div("",row(flag(e.status),e.date?sub("任务日期 "+e.date):null,e.attempt?sub("第 "+e.attempt+" 次尝试"):null),
            div("auto-reason",e.message||"未提供说明"),
            e.retry_at ? sub("重试计划 "+stamp(e.retry_at)) : null))));
      if(items.length>limit) {
        const prev=btn("上一页",()=>draw(start-limit),"small");
        const next=btn("下一页",()=>draw(start+limit),"small");
        prev.disabled=start===0;
        next.disabled=start+limit>=items.length;
        list.append(div("row end",prev,sub((start+1)+"–"+Math.min(start+limit,items.length)+" / "+items.length),next));
      }
    }
    task.onchange=status.onchange=()=>draw();
    draw();
    return panel("运行日志",stack(sub("按执行时间倒序排列，时间均为北京时间。"),list),[task,status]);
  }

  function editor(snapshot,initial,demo,dismiss,write) {
    const {pools,jobs}=snapshot;
    const kind=select(Object.entries(kinds),initial.kind,{id:"auto-kind"});
    const pool=select([["","选择股票池"],...pools.map(p=>[p.id,p.name+" · "+(markets[p.market]||p.market)])],
      initial.pool,{id:"auto-pool"});
    const mode=select(Object.entries(modes),initial.mode,{id:"auto-mode"});
    const clock=input(initial.time,{type:"time",step:60,required:true,id:"auto-time"});
    const attempts=select([0,1,2,3].map(n=>[String(n),retries(n)]),initial.retries,{id:"auto-retries"});
    const choices=div("auto-source",field("股票池",pool),field("行情来源",mode));
    const info=div("note"), change=div("row");
    const result=h("div",{class:"stack","aria-live":"polite"});
    let revision=0;
    function config() {
      return {kind:kind.value,time:clock.value,retries:Number(attempts.value),
        pool:kind.value==="close"?pool.value:"",mode:kind.value==="close"?mode.value:"csv"};
    }
    function invalidate() {
      revision++;
      result.replaceChildren();
      const close=kind.value==="close";
      choices.hidden=!close;
      const item=pools.find(p=>p.id===pool.value);
      const csvOnly=item?.market==="KR"||item?.basis==="raw";
      for(const opt of mode.options) opt.disabled=csvOnly&&opt.value!=="csv";
      if(csvOnly) mode.value="csv";
      const job=config(), match=current(jobs,job);
      info.replaceChildren(effects(job));
      if(close&&csvOnly) info.append(div("","韩国市场及原始价股票池仅支持 CSV。"));
      change.replaceChildren();
      if(close&&!item) {
        change.append(sub("先选择本次复盘的股票池。"));
        if(!demo) change.append(btn("管理股票池",()=>go("pools"),"text"));
      } else if(match) {
        change.append(sub(demo?"同类任务已有模拟样例。":"已有同类计划，确认启用将替换原配置。"),
          btn("载入已保存配置",()=>{
            clock.value=match.job.time;
            mode.value=match.job.mode;
            attempts.value=String(match.job.retries);
            invalidate();
          },"text"));
      }
    }
    for(const control of [kind,pool,mode,clock,attempts]) control.oninput=invalidate;
    invalidate();
    const check=btn("预览任务",async()=>{
      const job=config(), seq=++revision;
      result.replaceChildren();
      if(job.kind==="close"&&!job.pool) return toast("请先选择股票池。");
      if(!clock.reportValidity()) return;
      const plan=await api("automation.preview",{job});
      const valid=()=>seq===revision&&result.isConnected&&JSON.stringify(job)===JSON.stringify(config());
      if(!valid()) return;
      const {slot}=plan;
      const save=btn("保存并启用",async()=>{
        if(!valid()||demo||plan.blocked) return;
        const lines=[label(plan)+" · 北京时间 "+job.time+" · "+retries(job.retries),
          "下次触发 "+stamp(slot.next)+"（北京）","执行范围 "+plan.target,"联网范围 "+scope(plan),
          effects(job),current(jobs,job)?"将替换同类同池的原配置。":"",
          "仅在工作台服务运行期间执行。重新启动工作台会继续当前计划，直到手动暂停。"];
        if(!await confirm("启用自动化任务",lines.filter(Boolean).join("\n"),"确认启用")) return;
        if(!valid()) return toast("内容已变化，请重新预览。");
        await write("enable",{job,token:plan.token,confirmed:true});
      },"primary");
      const explanation=demo ? sub("模拟预览只供演练，不保存或执行。") :
        plan.blocked ? sub("请先处理以上阻碍，修改后重新预览。") :
          row(save,sub("重新启动工作台会继续执行，直到手动暂停。"));
      result.replaceChildren(div("auto-preview",
        div("row between",bold("执行预览 · "+label(plan)),flag(slot.status)),
        div("auto-preview-grid",schedule(plan,true),div("auto-cell",sub("本次窗口对应日期"),bold(slot.date||"待核"),
          sub(slot.end?"当日窗口结束 · 北京 "+stamp(slot.end):slot.reason)),
          div("auto-cell",sub("重试上限"),bold(retries(job.retries)))),
        div("",bold("执行范围　"),plan.target),div("",bold("联网范围　"),scope(plan)),
        message(plan),explanation));
      result.scrollIntoView({block:"nearest"});
    },"primary");
    return panel("配置任务",stack(
      div("auto-config",field("任务类型",kind),field("执行时刻 · 北京时间",clock),field("失败重试",attempts)),
      choices,info,change,row(check,sub("预览不联网、不写入文件，也不会启动任务。")),result),
      btn("收起",dismiss,"small"));
  }

  register("automation",async ctx=>{
    const root=div("automation stack"), demo=ctx.demo;
    let seq=0;
    async function write(action,args={}) {
      if(demo||!root.isConnected) return;
      const result=await api("automation."+action,args);
      if(!root.isConnected) return;
      toast(result.message);
      await refresh();
    }
    async function refresh() {
      const request=++seq;
      const snapshot=await api("automation.list");
      if(request!==seq) return;
      const {jobs,pools}=snapshot;
      const enabled=jobs.filter(p=>p.job.active);
      const edit=div("stack");
      const close=()=>edit.replaceChildren();
      function open(job,focus=true) {
        edit.replaceChildren(editor(snapshot,job,demo,close,write));
        if(focus) {
          edit.scrollIntoView({block:"nearest"});
          edit.querySelector("select").focus({preventScroll:true});
        }
      }
      const configure=()=>open({kind:pools.length?"close":"backup",pool:pools[0]?.id||"",
        mode:"csv",time:"16:45",retries:0},jobs.length>0);
      const stop=btn("全部停用",()=>write("stop"),"danger");
      stop.disabled=enabled.length===0;
      const actions=div("row",btn([icon("refresh",15),"刷新状态"],refresh),
        demo ? btn("切换到个人研究",()=>switchMode(false)) : stop);
      const banner=div("auto-banner",
        div("auto-cell",row(tag(demo?"模拟演练":"本机计划",demo?"info":"good"),
          bold("已启用 "+enabled.length+" / "+jobs.length+" 项"),sub("北京 "+stamp(snapshot.now))),
          sub(demo?"演示计划与日志只读。切换到个人研究后，才能保存和启用自己的任务。":
            "按北京时间排程。重启服务后继续已启用的计划。“全部停用”仅限本中心。公司资料更新、前瞻自动登记和模拟账户联动需分别停用。")),
        actions);
      const cards=jobs.map(p=>{
        const {job}=p;
        const active=job.active;
        const run=btn("载入设置",()=>open(job),"small");
        const pause=btn("暂停",()=>write("pause",{id:job.id}),"small danger");
        const mode=job.kind==="close" ? modes[job.mode]+" · "+(markets[p.market]||p.market) : null;
        return div("auto-job",
          div("auto-cell",row(icon(glyphs[job.kind],17),bold(label(p))),
            row(tag(active?"已启用":demo?"未启用":"已暂停",active?"good":""),sub(job.time+" 北京")),mode?sub(mode):null),
          schedule(p),
          div("auto-cell",row(tag(p.network.length?"联网":"离线",p.network.length?"info":""),sub(retries(job.retries))),
            h("details",null,h("summary",null,"执行与联网范围"),sub(p.target),sub(scope(p)))),
          p.blocked ? div("auto-cell",tag("暂缓执行","bad"),sub(p.blocked)) :
            p.last ? latest(p.last) : div("auto-cell",flag(p.slot.status),sub(p.slot.reason)),
          div("row auto-actions",run,!demo&&active?pause:null));
      });
      const planList=panel("任务计划",cards.length ? div("auto-cards",cards) :
        sub("尚未保存任务。请先配置、预览，核对联网范围后再确认启用。"),
        btn([icon("plus",16),"配置任务"],configure,"primary"));
      if(!jobs.length) configure();
      const children=[banner,snapshot.warning ? div("note caution",snapshot.warning):null,edit,planList,logs(snapshot)];
      root.replaceChildren(...children.filter(Boolean));
    }
    await refresh();
    return root;
  });
})();
