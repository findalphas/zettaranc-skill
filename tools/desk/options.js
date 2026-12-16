(() => {
  "use strict";
  const {register,api,h,btn,field,select,input,table,panel,empty,tag,toast,confirm,go}=window.Desk;
  const box=(cls,...children)=>h("div",{className:cls},...children);
  const row=(...children)=>box("row",...children);
  const stack=(...children)=>box("stack",...children);
  const sub=(...children)=>box("sub",...children);
  const note=(...children)=>box("note",...children);
  const markets={CN:"沪深",HK:"香港",US:"美国",KR:"韩国"};
  const sources={csv:"导入的 CSV",cache:"本地行情缓存",live:"联网采集行情"};
  const sessions={regular:"正常交易",short:"半日市",weekend:"周末",closed:"节假日休市",
                  exceptional:"临时休市",unverified:"休市表待核",late_open:"延后开盘",late_close:"开收盘均延后"};
  const status={early:"等待窗口",due:"执行窗口内",missed:"已过窗口",rest:"休市跳过",
                calendar_unknown:"缺少休市表"};
  const stamp=s=>s.replace("T"," ").slice(0,16);

  async function calendar(snapshot) {
    const info=snapshot.calendar;
    const day=input(snapshot.now.slice(0,10),{type:"date"});
    const board=box("stack");
    let request=0;
    async function check() {
      const date=day.value, id=++request;
      if (!date) return board.replaceChildren(note("请选择交易所当地日期。"));
      const regions=Object.keys(markets);
      const values=await Promise.all(regions.map(region=>api("settings.calendar",{region,day:date})));
      if (id!==request || date!==day.value) return;
      const rows=values.map((v,i)=>{
        const region=regions[i];
        const years=info.years[region]||[];
        const verified=years.includes(Number(date.slice(0,4)));
        const level=!verified?"warn":v.session==="short"?"info":v.ready?"good":"";
        return [markets[region],years.join("、")||"暂无",
          tag(!verified?"年度待核":sessions[v.session]||v.session,level),
          verified&&v.ready?v.ready:"—"];
      });
      board.replaceChildren(table(["市场","已核定年份","交易状态","日线最早可用 · 北京时间"],rows),
        sub("行情实际到达时间以数据源为准。缺少年度休市表时，任务暂停并等待核实。"));
    }
    day.addEventListener("input",()=>{ request++; board.replaceChildren(note("日期已更改，请点击查询日历。")); });
    await check();
    return panel("交易日历",stack(row(field("交易所当地日期",day),btn("查询日历",check,"primary")),
      board,h("details",{},h("summary",{},"核查日历版本与补表"),
        sub("当前版本 "+info.version+" · SHA-256 "+info.sha256),
        sub("韩国行情只使用本地 CSV。补充年度或临时休市请按项目 docs/trading-calendar.md 操作，重新启动后再核对。"))),
      tag("V"+info.version));
  }

  function backup() {
    const feedback=h("div",{role:"status"});
    async function run(create) {
      const text=create?"将 local 中的完整资料复制到 private/backups 新目录，并核对清单和内容。备份未加密，可能包含持仓和私人笔记。请等导入、复盘及编辑操作结束。":
        "离线核对最新备份的目录、文件和 SHA-256，不写入或恢复个人资料。";
      if (!await confirm(create?"创建本机备份":"校验最新备份",text,create?"确认备份":"开始校验")) return;
      feedback.replaceChildren(sub("正在逐项检查本机文件…"));
      try {
        const result=await api(create?"settings.backup":"settings.verify",{confirmed:true});
        feedback.replaceChildren(row(tag(create?"备份及校验完成":"校验通过","good"),sub(result.path)));
      } catch (e) {
        feedback.replaceChildren(note(e.message));
      }
    }
    return panel("本机备份",stack(
      sub("保留个人配置、持仓、行情、增量记录和报告。备份未加密，请另存到受保护的磁盘。"),
      row(btn("创建备份",()=>run(true)),btn("校验最新备份",()=>run(false))),feedback,
      h("details",{},h("summary",{},"如何恢复资料"),stack(
        sub("先暂停任务并退出工作台，再双击项目根目录的 RestoreLocal.cmd。核对备份和目标路径，输入 Y 后写入。"),
        sub("local 已存在时恢复到 private/recovered 下的新目录，保留现有资料。local 不存在时恢复到原位。"),
        sub("如需指定历史备份，参阅 docs/local-backup.md。恢复后双击 Start.cmd。")))));
  }

  function tasks(snapshot, pools) {
    const first=snapshot.config;
    const choices=pools.map(p=>[p.id,p.name+" · "+markets[p.market]+" · "+p.rows.length+" 只"]);
    const known=pools.some(p=>p.id===first.pool);
    const pool=select([["","请选择股票池"],...choices],known?first.pool:"");
    const clock=input(first.time,{type:"time",step:60});
    const mode=select(Object.entries(sources),first.mode);
    const active=stack(), preview=stack(), scope=sub(), saved=sub();
    let state=snapshot, revision=0;
    function config() {
      return {pool:pool.value,time:clock.value,mode:mode.value};
    }
    function selected() {
      return pools.find(p=>p.id===pool.value);
    }
    function reset() {
      revision++;
      const csvOnly=selected()?.market==="KR"||selected()?.basis==="raw";
      for (const option of mode.options) option.disabled=csvOnly&&option.value!=="csv";
      if (csvOnly) mode.value="csv";
      preview.replaceChildren();
      saved.replaceChildren("修改后请保存偏好，或重新预览并启用。");
      scope.replaceChildren(mode.value==="live"?
        "任务执行时将向行情源请求标的、基准和行业代码。预览及保存偏好均不联网。":
        mode.value==="csv"?"只读取该池已导入的日线。更新 CSV 后请重新预览。":
        "只读取本地行情缓存，没有快照时会提示缺项。");
    }
    for (const el of [pool,clock,mode]) el.addEventListener("input",reset);
    reset();
    saved.replaceChildren();
    async function refresh() {
      state=await api("settings.get",{});
      const info=state.active;
      const controls=[tag(info?"本次会话已启用":"任务未启用",info?"good":""),
        btn("刷新状态",refresh,"small")];
      if (info) controls.push(btn("暂停任务",async()=>{
        const result=await api("settings.stop",{});
        preview.replaceChildren();
        toast(result.message);
        await refresh();
      },"danger"));
      active.replaceChildren(row(...controls));
      if (info) active.append(sub(info.name+" · 每个交易日 "+info.config.time+" · "+sources[info.config.mode]+
        (info.done?" · 最近执行 "+info.done:"")));
      if (state.last) active.append(note(state.last));
    }
    async function save() {
      if (!clock.value) return toast("请填写有效的北京时间");
      if (selected()?.basis==="raw" && mode.value!=="csv") return toast("原始价股票池仅支持导入的 CSV");
      const cfg=config();
      await api("settings.save",cfg);
      saved.replaceChildren("已保存 "+(selected()?.name||"未指定股票池")+" · "+cfg.time+" · "+sources[cfg.mode]+
        "。保存不会启动或更改已启用的任务。");
    }
    async function plan() {
      if (!selected()) return toast("请先选择股票池");
      if (!clock.value) return toast("请输入执行时刻");
      const cfg=config(), item=selected(), sequence=++revision;
      const out=await api("settings.preview",cfg);
      if (sequence!==revision) return;
      if (out.revision!==item.revision) {
        preview.replaceChildren(note("股票池已更改，请重新进入设置页后预览。"));
        return;
      }
      const slot=out.slot;
      const symbols=out.symbols;
      const windowText=slot.start && slot.end?stamp(slot.start)+" 至 "+stamp(slot.end)+"（北京时间）":"本日不执行";
      const disclosure=cfg.mode==="live"?"本次会话在执行窗口向行情源请求以下代码，不传持仓或笔记。":"仅读取本机材料。";
      preview.replaceChildren(row(tag(status[slot.status]||slot.status,slot.status==="due"?"good":"info"),
        h("strong",{},slot.name+" · "+markets[slot.market]),sub("目标交易日 "+(slot.as_of||"休市"))),
        sub("当次窗口　"+windowText),sub(disclosure),sub(symbols.join("、")));
      if (slot.warning) preview.append(note(slot.warning));
      if (slot.status==="calendar_unknown") return;
      if (state.active) {
        preview.append(sub("请先暂停现有任务，再预览并启用新任务。"));
        return;
      }
      preview.append(btn("启用本次任务",async()=>{
        if (!await confirm("启用收盘复盘任务",slot.name+" · 每个交易日 "+cfg.time+" · "+sources[cfg.mode]+
          "\n"+windowText+"\n"+disclosure+"\n"+symbols.join("、")+
          "\n将自动生成本机日报。若当前处于执行窗口，可能立即执行。退出工作台服务后停用。","确认启用")) return;
        if (sequence!==revision) return toast("设置已变化，请重新预览");
        await api("settings.start",{...cfg,confirmed:true,revision:out.revision});
        preview.replaceChildren();
        await refresh();
        toast("本次会话任务已启用");
      },"primary"));
    }
    const tasksPanel=panel("收盘复盘任务",stack(
      active,
      sub("只在本次工作台服务运行期间生效。按北京时间和收盘数据可用时间中较晚者执行，窗口为 30 分钟。退出服务后需重新启用。"),
      snapshot.warning?note(snapshot.warning):null,
      first.pool&&!known?note("原股票池已不存在，请重新选择。"):null,
      pools.length?box("grid3",field("股票池",pool),field("行情来源",mode),field("北京时间",clock)):
        empty("暂无个人股票池","先建立股票池，再选择行情来源和执行时刻。",btn("管理股票池",()=>go("pools"))),
      pools.length?stack(scope,row(btn("保存偏好",save),btn("预览任务",plan,"primary")),saved,preview):null));
    return {tasksPanel,refresh};
  }

  register("settings",async ctx=>{
    const snapshot=await api("settings.get",{});
    const days=await calendar(snapshot);
    if (ctx.demo) return stack(days,panel("任务与备份",note("模拟研究与个人资料分开保存。切换到个人研究后，可设置收盘复盘任务、备份资料与校验副本。")));
    const list=await api("pool.list",{});
    const task=tasks(snapshot,list.pools);
    await task.refresh();
    return stack(task.tasksPanel,days,backup());
  });
})();
