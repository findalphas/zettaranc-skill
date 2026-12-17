"""离线标注页。只接收截断后的显示字段；本文件不保存任何题目答案。"""
from html import escape
import json


VERSION="blind-216-v1"
RESEARCH={
    "signal":("当日新信号",["B1","B2","B3","无新增","信息不足"]),
    "status":("前序状态",["失效","仍有效","到期","无前序","信息不足"]),
    "view":("研究态度",["关注","等待","否决","信息不足"]),
    "why":("主要依据",["推进和回撤","量能","J 值","前序与时限","防线","环境","过热","经营资料","交易纪律","证据不足"]),
    "counter":("最需复核",["涨幅过热","量价不符","时限或防线","行业环境","原话语境","基本面与估值","成交限制","缺少日线"])
}
TASKS=[
    dict(kind="日线 CSV",text="在解压好的项目里，尝试把一份样例日线 CSV 导入个人研究，生成并导出报告。只使用公开样例。"),
    dict(kind="存储 ETF",text="尝试获取 DRAM.US 的公开资料，判断它适合按什么口径研究，并检查资料日期。"),
    dict(kind="韩国股票",text="尝试获取 000660.KS，核对上市市场、报告币种、财务期间和一项缺失信息。"),
    dict(kind="断网重开",text="在没有网络的环境重新打开已生成的报告，核对批次或报告指纹。未保存成功或无法离线时如实记录。"),
    dict(kind="估值停算",text="找一份无法可靠计算企业每股价值的报告，判断应保留哪些空白、哪里能查原因。")
]
TRIAL={
    "outcome":("任务结果",["独立完成","提示后完成","未完成","未尝试"]),
    "time":("用时",["不足 2 分钟","2 至 5 分钟","5 至 15 分钟","15 分钟以上","未尝试"]),
    "barrier":("主要卡点",["无","安装启动","入口难找","代码或列名","资料下载","口径难懂","找不到报告","离线重开","其他","未尝试"]),
    "evidence":("能独立说明的限制",["资料缺失","期间或币种","适用对象","时间截点","估值口径","来源冲突","缺少保存记录","无法解释","未尝试"]),
    "config":("手工改动设置",["没有","改过","不清楚","未尝试"])
}

STYLE="""
:root{font:16px/1.6 system-ui,sans-serif;color:#172f39;background:#f2f5f6}
main{max-width:920px;margin:auto;padding:16px}h1{font-size:1.7rem;line-height:1.25}
section,fieldset,details,footer{background:white;border:1px solid #d2dfe2;border-radius:12px;padding:18px;margin:14px 0;min-width:0}
fieldset{padding-top:10px}legend{font-weight:bold;background:#164e55;color:white;padding:3px 12px;border-radius:7px}
p{margin:6px 0}summary{cursor:pointer;font-weight:bold}.scroll{overflow:auto}
table{width:100%;font-variant-numeric:tabular-nums;white-space:nowrap;font-size:.9rem;border-collapse:collapse}
th,td{padding:6px 8px;text-align:right;border-bottom:1px solid #e0e7eb}
th{background:#eff6f7}tr:last-child td{font-weight:bold;color:#075950}
.choices{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(142px,1fr));margin-top:16px}
label{display:grid;gap:4px;font-size:.91rem}select,button{font:inherit;padding:9px;border-radius:7px;border:1px solid #96acb6;background:white;color:inherit}
button{background:#075950;color:white;cursor:pointer}select:focus,button:focus{outline:3px solid #ae6911}
footer{position:sticky;bottom:4px;display:flex;flex-wrap:wrap;align-items:center;gap:12px}
@media(max-width:480px){main{padding:4px}fieldset,section,footer,details{padding:12px}.choices{grid-template-columns:1fr}}
"""
SCRIPT="""
const form=document.querySelector("form"),progress=document.querySelector("output");
const groups=[...document.querySelectorAll("fieldset")];
function show(){
  const done=groups.filter(g=>!g.querySelector("select:invalid")).length;
  progress.textContent="已完成 "+done+" / "+groups.length+" 题";
}
form.addEventListener("change",e=>{
  if(e.target.name==="outcome"){
    const skipped=e.target.value==="未尝试";
    for(const f of e.target.closest("fieldset").querySelectorAll("select")){
      if(f===e.target)continue;
      if(skipped)f.value="未尝试";else if(f.value==="未尝试")f.value="";
    }
  }
  show();
});
show();
function ordered(value){
  if(value===null||typeof value!=="object")return value;
  return Object.fromEntries(Object.keys(value).sort().map(k=>[k,ordered(value[k])]));
}
form.addEventListener("submit",async e=>{
  e.preventDefault();
  const doc=JSON.parse(form.dataset.meta);
  doc.answers={};
  for(const group of groups){
    const row=Object.fromEntries([...group.querySelectorAll("select")].map(f=>[f.name,f.value]));
    if(doc.slot==="T"&&Object.values(row).some(v=>(v==="未尝试")!==(row.outcome==="未尝试"))){
      group.scrollIntoView();progress.textContent="请统一本项的未尝试选项";return;
    }
    doc.answers[group.dataset.q]=row;
  }
  try{
    const bytes=new TextEncoder().encode(JSON.stringify(ordered(doc)));
    const sha=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
    doc.sha256=Array.from(sha,b=>b.toString(16).padStart(2,"0")).join("");
    const a=document.createElement("a");
    a.download="answers-"+doc.batch.slice(0,8)+"-"+doc.slot+".json";
    a.href=URL.createObjectURL(new Blob([JSON.stringify(doc)],{type:"application/json"}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
    progress.textContent="已生成答卷。请仅将 JSON 交给组织者。";
  }catch(err){
    progress.textContent="浏览器无法生成校验值。请使用支持本地文件加密摘要的新版 Chrome 或 Edge。";
  }
});
"""
RULES="""<details><summary>标注口径与表格说明</summary>
<p>判断当日新增信号和进入当日时已有信号的状态。晋级且原信号未触线记为仍有效。无前序与资料不足分开。纪要是情景转述，允许选信息不足。研究态度只表示是否继续跟踪。</p>
<p>行情以昨收为 100。涨幅为百分数，量比为相对昨天或此前五日均量的倍数。序号负值表示距今日的交易日数。价格与指标显示有舍入。</p>
<p>普通 B1 需有量推进，缩量回撤且守起涨低点，距近期高点回落 3% 至 20%，未过热，当日无放量下跌或风险警报。放量下跌指当日收阴且较昨收下跌，成交量不低于此前五日均量的 1.3 倍。J 小于 13，低点或收盘不低于昨日对应值，量不超前五均，前序窗口空闲。</p>
<p>B2 需有效 B1，阳线且上涨至少 4%，成交量大于昨日，J 回升并低于 55。B3 需有效 B2，收阳上涨，实体不超过 3%，收盘高于 B2 收盘。风险警报会阻止新增。</p>
<p>收盘触及或跌破防线，或出现风险形态，先核对失效。B1、B2、B3 各可观察其后 5、2、10 个交易日，超期另记。按自己的证据判断并指出最需复核的一项。</p></details>"""


def render(meta,items,spec):
    trial=meta["slot"]=="T"
    title="首次使用记录" if trial else "独立判读 · "+meta["slot"]
    intro=("每项只填实际经历。未尝试的项目可跳过操作，选择未尝试即可。只使用公开样例，联网获取资料须自行确认。"
           if trial else "请独立作答。完成前不要查看完整项目、其他答卷或后续行情。每道题只根据当前所给资料判断。")
    attrs=escape(json.dumps(meta,separators=(",",":")))
    chunks=[f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{title}</title><style>{STYLE}</style><main><h1>{title}</h1><section>
<p>批次 {meta['batch'][:8]} · 本页完全离线，不登记姓名，不读取本机文件，不上传结果。</p>
<p>{intro} 关闭前请导出答卷。刷新页面可能丢失选择。</p></section>""",
            "" if trial else RULES,f'<form data-meta="{attrs}" autocomplete="off">']
    for i,(qid,item) in enumerate(items,1):
        chunks.append(f'<fieldset data-q="{qid}"><legend>{i}　{escape(item["kind"])}</legend><p>{escape(item["text"])}</p>')
        if item.get("rows"):
            headers=("交易日","开","高","低","收","涨幅 %","量比昨日","量比前五","J")
            chunks.append('<div class="scroll"><table><thead><tr>'+''.join('<th scope="col">'+s+'</th>' for s in headers)+'</tr></thead><tbody>')
            for row in item["rows"]:
                chunks.append("<tr>"+''.join('<td>'+escape(v)+'</td>' for v in row)+"</tr>")
            chunks.append("</tbody></table></div>")
        chunks.append('<div class="choices">')
        for key,(label,options) in spec.items():
            chunks.append(f'<label>{escape(label)}<select name="{key}" required><option value="">请选择</option>')
            chunks.extend(f'<option>{escape(s)}</option>' for s in options)
            chunks.append("</select></label>")
        chunks.append("</div></fieldset>")
    chunks.append('<footer><button type="submit">导出匿名答卷</button><output aria-live="polite"></output></footer></form></main>')
    return "".join(chunks)+"<script>"+SCRIPT+"</script></html>"
