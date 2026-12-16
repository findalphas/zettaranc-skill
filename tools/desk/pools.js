(() => {
  "use strict";
  const {register, api, h, btn, field, select, input, table, panel, tag, toast, confirm, go} = window.Desk;
  const basisOptions = [
    ["split","拆股调整"], ["total","总回报复权"], ["qfq","前复权 ‧ 沪深"], ["raw","原始价 ‧ 仅 CSV"]
  ];
  const market = {US:"美国",HK:"香港",CN:"沪深",KR:"韩国"};
  const labels = ["代码","基准","行业代码","类型","行业名称"];
  const keys = ["symbol","benchmark","sector","kind","label"];
  const div = (cls, ...children) => h("div",{class:cls}, ...children);
  const note = (...children) => div("muted",...children);
  const saved = pool => ({id:pool.id, revision:pool.revision});
  const kind = item => item.kind === "ETF" ? "ETF" : "股票";
  const members = pool => pool.rows.map(r => keys.map(k => {
    const v = r[k] || "";
    return /[,\t，"]/.test(v) ? '"'+v.replaceAll('"','""')+'"' : v;
  }).join(",")).join("\n");

  function upload(pool) {
    const files = new Map();
    const pending = div("stack");
    const roles = new Map();
    for(const r of pool.rows) {
      for(const [code,role] of [[r.symbol,"标的"], [r.benchmark,"基准"], [r.sector,"行业"]]) {
        if(!code) continue;
        if(!roles.has(code)) roles.set(code,new Set());
        roles.get(code).add(role);
      }
    }
    const rows = [...roles].map(([code, usages], i) => {
      const entry = pool.bars[code];
      const picker = input("",{type:"file",accept:".csv,text/csv",id:"pool-bars-"+i,
                                "aria-label":"上传 "+code+" 日线"});
      picker.addEventListener("change",() => {
        pending.replaceChildren();
        if(picker.files[0]) files.set(code,picker.files[0]);
        else files.delete(code);
      });
      return [h("strong",null,code),[...usages].join(" · "),
        entry ? entry.count+" 根" : tag("未导入","warn"),
        entry ? entry.first+" 至 "+entry.last : "—",picker];
    });
    const checkBars = btn("核对行情", async () => {
      pending.replaceChildren();
      if(!files.size) return toast("请先选择至少一份 CSV 文件","warn");
      if([...files.values()].reduce((n,f) => n+f.size,0)>12*1024*1024)
        return toast("请分批选择文件，每批合计不超过 12 MB","warn");
      const current = new Map(files);
      const series = [];
      for(const [symbol,file] of current) series.push({symbol,text:await file.text()});
      const payload = {...saved(pool),series};
      const {checked} = await api("pool.checkbars",payload);
      const unchanged = () => current.size === files.size && [...current].every(([s,f]) => files.get(s)===f);
      if(!unchanged()) return toast("选择的文件已变化，请重新核对","warn");
      const summary = Object.entries(checked).map(([s,b]) => [
        s, b.count+" 根", b.first, b.last, b.warning || "通过",
        pool.bars[s] ? (pool.bars[s].sha256===b.sha256 ? "内容相同" : "更新数据") : "新增"
      ]);
      const save = btn("保存行情",async () => {
        if(!unchanged()) return toast("选择的文件已变化，请重新核对","warn");
        const replacing = Object.keys(checked).some(s => pool.bars[s] && pool.bars[s].sha256!==checked[s].sha256);
        if(replacing && !await confirm("更新已有行情","更换当前池对应的日线快照。已封存的报告会保留原来的输入。","更新行情")) return;
        const result = await api("pool.bars",payload);
        toast("已保存 "+series.length+" 份日线");
        go("pools",{pool:result.pool.id});
      },"primary");
      pending.replaceChildren(table(["证券","根数","起始日","最后日","日历","变动"],summary),
        div("row",save,note("请确认文件与代码对应，标的、基准及行业的价格口径一致。")));
    });
    return panel("本地日线",div("stack",
      note("选择 UTF-8 CSV，按交易日升序。标的至少 91 根，基准和行业至少 61 根，最近 21 根须对齐。导入时间由本机记录。"),
      h("code",null,"date,open,high,low,close,volume"),
      table(["代码","用途","已有行情","日期范围","选择日线文件"],rows),
      div("row",checkBars,note("可以分批保存。未选择的文件保持原样。")),pending
    ),tag(pool.ready+" / "+pool.count+" 已配齐",pool.ready===pool.count ? "good" : "warn"));
  }

  function editor(ctx, pool, onCancel) {
    const name = input(pool?.name || "",{id:"pool-name",maxLength:32,placeholder:"如 半导体观察"});
    const basis = select(basisOptions,pool?.basis || "split",{id:"pool-basis"});
    const text = h("textarea",{id:"pool-text",rows:6,spellcheck:false,
      placeholder:"DRAM.US,SPY.US,SOXX.US,ETF,半导体\nMU.US,SPY.US,SOXX.US,EQUITY,半导体"});
    text.value = pool ? members(pool) : "";
    const file = input("",{id:"pool-file",type:"file",accept:".csv,.txt,.json,text/csv,text/plain,application/json",
      "aria-label":"导入证券清单"});
    const result = div("stack");
    const reset = () => result.replaceChildren();
    for(const ui of [name,basis,text]) ui.addEventListener("input",reset);
    file.addEventListener("change",async () => {
      const f = file.files[0];
      if(!f) return;
      if(f.size > 150000) return toast("文件过大，请分批导入清单","warn");
      if(text.value.trim() && !await confirm("载入证券清单","用文件内容替换编辑框里的文字，须预览并保存后才会改变股票池。","载入")) {
        file.value="";
        return;
      }
      const raw = await f.text();
      if(/\.json$/i.test(f.name)) {
        try {
          const config = JSON.parse(raw);
          if(!Array.isArray(config.targets) || !config.targets.length) throw Error();
          const bases = new Set(config.targets.map(t=>t.basis || "split"));
          if(bases.size!==1 || !basisOptions.some(([b])=>bases.has(b))) throw Error();
          const rows = config.targets.map(t=>({
            symbol:t.symbol,benchmark:t.benchmark || "",sector:t.sector || "",
            kind:t.kind || "",label:config.sectors?.[t.id] || ""
          }));
          if(rows.some(r=>!r.symbol || !Object.values(r).every(v=>typeof v==="string"&&!/[\r\n]/.test(v)))) throw Error();
          text.value=members({rows});
          basis.value=[...bases][0];
          if(!name.value) name.value=f.name.replace(/\.json$/i,"").slice(0,32);
          toast("已载入配置中的全部行情目标，未读取缓存、路径与其他设置");
        } catch {
          file.value="";
          return toast("请使用含 targets、同一价格口径的自选配置，例如 local/starter/us.json","warn");
        }
      } else text.value=raw;
      entry.replaceChildren();
      reset();
      file.value="";
    });
    const payload = () => ({name:name.value,basis:basis.value,text:text.value});
    const entry = div("stack");
    function editItem(checked=null,index=-1) {
      const values = checked && index>=0 ? checked.rows[index] : {};
      const fields = keys.map(k=>k==="kind"
        ? select([["","按常见代码预填"],["EQUITY","股票"],["ETF","ETF"]],values.kind || "")
        : input(values[k] || "",{placeholder:({symbol:"DRAM.US",benchmark:"同市场默认基准",
                                             sector:"可选，如 SOXX.US",label:"可选"})[k]}));
      const submit = btn(index<0 ? "添加到清单" : "更新这一行",async () => {
        const item = Object.fromEntries(keys.map((key,i)=>[key,fields[i].value]));
        const before = payload();
        const next = {...before,rows:[item]};
        if(index>=0) {
          next.text="";
          next.rows=checked.rows.map((row,i)=>i===index ? item : row);
        }
        const normalized = await api("pool.preview",next);
        if(JSON.stringify(before)!==JSON.stringify(payload())) return;
        if(index<0 && !normalized.duplicates.length && normalized.count>1)
          normalized.rows.push(normalized.rows.shift());
        text.value=members(normalized);
        entry.replaceChildren();
        show(normalized);
      },"primary");
      entry.replaceChildren(div("grid3",...fields.map((f,i)=>field(labels[i],f))),
        div("row",submit,btn("取消",()=>entry.replaceChildren(),"quiet")));
      fields[0].focus();
    }
    text.addEventListener("input",()=>entry.replaceChildren());
    const preview = btn("预览清单",async () => {
      reset();
      entry.replaceChildren();
      const raw = payload();
      const checked = await api("pool.preview",raw);
      if(JSON.stringify(raw)!==JSON.stringify(payload())) return;
      show(checked);
    },"primary");
    function show(checked) {
      const message = checked.duplicates.length
        ? "已合并 "+checked.duplicates.length+" 条重复记录"
        : "未发现重复";
      const data = checked.rows.map((r,i) => [r.symbol,r.benchmark,r.sector || "—",kind(r),r.label || "—",
        div("row",btn("修改",()=>editItem(checked,i),"small"),btn("移除",()=>{
          const rows=checked.rows.filter((_,n)=>n!==i);
          entry.replaceChildren();
          text.value=members({rows});
          if(rows.length) show({...checked,rows,count:rows.length,duplicates:[]});
          else reset();
        },"small"))]);
      const content = [
        div("row",tag(market[checked.market]+" · "+checked.count+" 只","good"),note(message)),
        table([...labels,"编辑"],data),
        note("缺省基准按市场补全。请确认证券类型与价格口径，日线 CSV 沿用此处填写的身份，联网或缓存以报价源为准。")
      ];
      if(ctx.demo) content.push(div("note","这是模拟预览。请切换到个人模式后再导入和保存。"));
      else {
        const save = btn("保存股票池",async () => {
          if(entry.childElementCount) return toast("请先完成或取消逐只编辑","warn");
          if(pool && pool.basis!==checked.basis && Object.keys(pool.bars).length &&
             !await confirm("更换价格口径","已有日线将和此股票池解除关联，需按新口径重新导入。旧版本及报告仍保留。","继续保存")) return;
          const sent = {name:checked.name,basis:checked.basis,rows:checked.rows};
          const response = await api("pool.save",pool ? {...sent,...saved(pool)} : sent);
          toast("已保存 "+response.pool.name+" · "+response.pool.count+" 只");
          go("pools",{pool:response.pool.id});
        },"primary");
        content.push(div("row",save));
      }
      result.replaceChildren(...content);
    }
    const controls = [preview,btn("逐只添加",()=>editItem()),btn("填入示例",async () => {
      if(text.value.trim() && !await confirm("填入示例","将替换编辑框中的清单，已保存的股票池保持不变。","填入")) return;
      if(!name.value) name.value="半导体观察";
      basis.value="split";
      text.value=text.placeholder;
      entry.replaceChildren();
      reset();
    },"quiet")];
    if(onCancel) controls.push(btn("取消编辑",onCancel,"quiet"));
    return panel(pool?"编辑股票池":"新建股票池",div("stack",
      div("grid2",field("股票池名称",name),field("价格口径",basis)),
      field("证券清单",text,"每行一只，可只填代码。完整列顺序为代码、基准、行业代码、类型、行业名称。删除整行即可移除该证券。"),
      note("沪深、香港、美国、韩国分池录入。类型填 EQUITY 或 ETF。韩国代码用六位数字加 .KS 或 .KQ，须填同市场基准，仅使用本地 CSV。"),
      div("row",file,note("支持 TXT、CSV 或自选配置 JSON。CSV 可含表头 symbol,benchmark,sector,kind,label。")),
      div("row",...controls),entry,result));
  }

  register("pools",async ctx => {
    const top = div("stack pools");
    const {pools} = ctx.demo ? {pools:[]} : await api("pool.list",{});
    const body = div("stack");
    if(ctx.demo) top.append(div("note","模拟模式可试填和预览证券。切换到个人模式后，可编辑自选、导入日线和生成个人日报。"));
    if(!pools.length) {
      top.append(editor(ctx,null));
      return top;
    }
    const active = pools.find(p => p.id===ctx.params.pool) || pools[0];
    const picker = select(pools.map(p=>[p.id,p.name+" · "+market[p.market]+" · "+p.count+" 只"]),active.id,
                          {"aria-label":"切换股票池"});
    picker.onchange = () => go("pools",{pool:picker.value});
    const show = () => {
      const controls = [
        btn("编辑清单",() => body.replaceChildren(editor(ctx,active,show)),"quiet"),
        btn("移除股票池",async () => {
          if(!await confirm("移除 "+active.name,"从当前列表移除此股票池。历史配置、日线快照和已生成的报告保留。","移除")) return;
          await api("pool.delete",saved(active));
          toast("已从列表移除");
          go("pools");
        },"danger"),
        btn("生成日报",() => go("reports",{pool:active.id}),"primary")
      ];
      const data = active.rows.map(r => [
        h("strong",null,r.symbol),tag(kind(r),r.kind==="ETF"?"info":""),r.benchmark,
        [r.label,r.sector].filter(Boolean).join(" · ") || "—",
        r.ready ? tag("已配齐","good") : "待导入 "+r.missing.join("、")
      ]);
      const title = panel(active.name,[
        div("row",tag(market[active.market]),tag(basisOptions.find(([k])=>k===active.basis)[1]),
          note(active.count+" 只证券 · "+active.ready+" 只配齐本地日线")),
        table(["证券","类型","市场基准","行业与参照","CSV 状态"],data)
      ],controls);
      body.replaceChildren(title,upload(active));
    };
    top.append(div("row",picker,btn("新建股票池",() => body.replaceChildren(editor(ctx,null,show)))),body);
    show();
    return top;
  });
})();
