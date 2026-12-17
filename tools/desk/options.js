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
      const text=create?"将 local 中的运行资料复制到 private/backups 新目录，并核对清单和内容。独立原始资料库需另行备份。备份未加密，可能包含持仓和私人笔记。请等导入、复盘及编辑操作结束。":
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
      sub("保留个人配置、持仓、行情、增量记录和报告。独立原始资料库需另行备份。备份未加密，请另存到受保护的磁盘。"),
      row(btn("创建备份",()=>run(true)),btn("校验最新备份",()=>run(false))),feedback,
      h("details",{},h("summary",{},"如何恢复资料"),stack(
        sub("暂停各项任务并退出服务。换机时先运行 RestoreLocal.cmd，再启动工作台。核对目标后输入 Y。"),
        sub("已有 local 时恢复到 private/recovered 下的新目录，工作台仍读取原来的 local。没有 local 时才恢复到原位。"),
        sub("恢复完成后再用 Open.cmd。提前运行 Open.cmd --check 也会创建 local。详见 docs/local-backup.md。")))));
  }

  function vaultSummary(v) {
    const item=(label,value)=>h("div",{},sub(label),h("b",{},value));
    const totals=v.files>0?row(tag(v.files.toLocaleString("zh-CN")+" 个文件","info"),
      h("span",{},"原图 "+v.images.toLocaleString("zh-CN")+" 张"),h("span",{},"图册 "+v.pages+" 页"),
      h("span",{},"快照内 "+v.documents+" 份文档"),
      h("span",{},(v.bytes/1048576).toLocaleString("zh-CN",{maximumFractionDigits:2})+" MiB")):null;
    return stack(box("grid2",item("资料库路径",v.path),item("备份路径",v.backup_path)),
      row(sub("上次备份"),v.latest||"暂无备份"),totals,
      v.digest?h("details",{},h("summary",{},"查看清单 SHA-256"),h("code",{},v.digest)):null);
  }

  async function vault() {
    const states={ready:["已就绪","good"],missing:["未找到资料库","warn"],
      legacy:["待迁移","warn"],invalid:["需检查","bad"]};
    const badge=row(),overview=stack(),actions=row(),preview=stack();
    const feedback=h("div",{role:"status",class:"stack"});
    const path=input("",{autocomplete:"off",spellcheck:false});
    const backupPath=input("",{autocomplete:"off",spellcheck:false});
    const clearPreview=()=>preview.replaceChildren();
    path.oninput=backupPath.oninput=clearPreview;
    const editor=h("details",{},h("summary",{},"更改资料库与备份路径"),stack(
      sub("请填写项目外已有资料库和独立备份目录的完整路径。保存只切换位置，原有文件和备份都留在原处。"),
      box("grid2",field("资料库目录",path),field("备份目录",backupPath)),
      row(btn("检查并预览",()=>inspect(false)),btn("恢复默认路径",()=>inspect(true),"quiet")),preview));
    const controls=stack(actions,editor);
    const section=panel("独立原始资料库",stack(overview,controls,feedback,
      sub("在项目根目录双击 OpenSourceImages.cmd 本机查看原图。工作台不提供原始网页或压缩包下载。"),
      h("details",{},h("summary",{},"如何迁移或恢复原始资料"),
        sub("退出工作台后，双击 MigrateArchive.cmd 迁移旧资料，或双击 RestoreArchive.cmd 从备份恢复。重新打开工作台后，请核验整库。"))),badge);

    async function run(message,task) {
      if(controls.inert)return;
      controls.inert=true;
      feedback.replaceChildren(sub(message));
      try {
        const result=await task();
        feedback.replaceChildren(...(result?[result]:[]));
      } catch(e) {
        feedback.replaceChildren(box("note caution",e.message));
      } finally {
        controls.inert=false;
      }
    }
    function show(v) {
      const ready=v.state==="ready";
      badge.replaceChildren(tag(v.custom?"自定义路径":"默认路径"),tag(...(states[v.state]||states.invalid)));
      overview.replaceChildren(vaultSummary(v));
        if(v.message&&!v.files)overview.append(ready?sub(v.message):box("note caution",v.message));
      if(ready&&!v.files)overview.append(sub("点击「核验整库」检查文件并查看资料统计。"));
      const verify=btn("核验整库",()=>run("正在逐项核验资料库…",async()=>{
        const result=await api("vault.verify");
        show(result);
        if(result.state==="ready")return note("整库核验通过。");
      }));
      const save=btn("备份原始资料",async()=>{
        if(!await confirm("备份原始资料","将整库备份到上方的备份目录并校验。备份未加密，请确保目录受保护。","确认备份"))return;
        await run("正在备份并校验，请稍候…",async()=>{
            const result=await api("vault.backup",{confirmed:true,path:v.path,backup_path:v.backup_path});
          show(result);
          return note(result.created?"资料库备份及校验完成。":"已有相同备份，校验通过。");
        });
      },"primary");
      const check=btn("校验资料库备份",()=>run("正在检查最近一次资料库备份…",async()=>{
        const result=await api("vault.checkbackup");
          return note(result.message+" · "+result.name+" · "+result.files+" 个文件");
      }));
      verify.disabled=save.disabled=!ready;
      check.disabled=!v.latest;
      actions.replaceChildren(verify,save,check);
    }
    async function inspect(reset) {
      clearPreview();
      const data={path:reset?"":path.value.trim(),backup_path:reset?"":backupPath.value.trim()};
      if(!reset&&(!data.path||!data.backup_path)){
        feedback.replaceChildren(note("请填写两个完整路径，或选择「恢复默认路径」预览默认位置。"));
        return;
      }
      await run("正在核验目标资料库和备份路径…",async()=>{
        const result=await api("vault.preview",data);
        if(result.state!=="ready"||!result.token)return box("note caution",result.message||"检查未通过，原路径保持不变。");
        path.value=result.path;
        backupPath.value=result.backup_path;
        preview.replaceChildren(note(reset?"默认路径检查通过，尚未保存。":"目标路径检查通过，尚未保存。"),
          vaultSummary(result),row(btn("确认保存路径",()=>run("正在复核并保存路径…",async()=>{
            clearPreview();
            const next=await api("vault.configure",{...data,token:result.token,confirmed:true});
            show(next);
            editor.open=false;
            return note("路径已保存，未移动任何文件。");
          }),"primary"),btn("取消",clearPreview)));
      });
    }
    await run("正在读取资料库状态…",async()=>{
      const current=await api("vault.status");
      path.value=current.path;
      backupPath.value=current.backup_path;
      show(current);
    });
    return section;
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
    if(ctx.demo)return stack(days,jobs,panel("备份与独立原始资料库",note("请切换到个人研究后再管理资料库和本机备份。")));
    const list=await api("pool.list",{});
    return stack(defaults(snapshot,list.pools),jobs,days,await vault(),backup());
  });
})();
