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

  function defaults(snapshot,pools) {
    const cfg=snapshot.config;
    const pool=select([["","请选择股票池"], ...pools.map(v=>[v.id,v.name+" · "+markets[v.market]])],
      pools.some(p=>p.id===cfg.pool)?cfg.pool:"");
    const mode=select(Object.entries(sources),cfg.mode);
    const hint=sub();
    function change(){
      const current=pools.find(p=>p.id===pool.value);
      const csv=current?.market==="KR"||current?.basis==="raw";
      for(const option of mode.options) option.disabled=csv&&option.value!=="csv";
      if(csv)mode.value="csv";
      hint.replaceChildren("仅设置手工复盘偏好。联网行情仍需每次确认，现有自动计划不受影响。");
    }
    pool.onchange=mode.onchange=change;
    change();
    return panel("手工复盘偏好",stack(snapshot.warning?note(snapshot.warning):null,
      row(field("默认股票池",pool),field("行情偏好",mode),
        btn("保存偏好",async()=>{
          await api("settings.save",{pool:pool.value,mode:mode.value,time:cfg.time});
          hint.replaceChildren("偏好已保存，未启动任务。");
        },"primary")),hint));
  }

  register("settings",async ctx=>{
    const snapshot=await api("settings.get",{});
    const days=await calendar(snapshot);
    const jobs=panel("管理定时任务",stack(sub("预览计划、核对联网范围、查看日志或暂停任务。"),
      row(btn("打开自动化中心",()=>go("automation"),"primary"))));
    if(ctx.demo)return stack(days,jobs,panel("备份",note("请切换到个人研究后再备份本机资料。")));
    const list=await api("pool.list",{});
    return stack(defaults(snapshot,list.pools),jobs,days,backup());
  });
})();
