"""核验 Markdown 归档、链接、摘要日期边界与离线脚本。"""
import sys,csv,hashlib,datetime,re,subprocess
sys.dont_write_bytecode=True
from lookup import entries,load,data
from metrics import compute
from views import dataset
if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8')
root=data.parent
def check(ok,msg):
    if not ok:raise ValueError(msg)
def run(*args,fail=False):
    r=subprocess.run([sys.executable,'-B','-X','utf8',str(root/'scripts/lookup.py'),'--base-only',*args],capture_output=True,encoding='utf8')
    check(r.returncode==(2 if fail else 0),str(args)+r.stderr)
    return r.stdout
sessions=load('sessions.json');sources=load('sources.json');aliases=load('aliases.json')
catalog={u['key']:u for u in sources}
check(len(catalog)==len(sources),'网页编号重复')
with (data/'manifest.csv').open(encoding='utf-8-sig',newline='') as f:
    rows=list(csv.DictReader(f))
    files={r['文件']:r for r in rows}
    check(len(rows)==len(files),'清单重复')
check(not list(root.rglob('*.txt')),'发现旧文本格式')
check(set(files)=={'notes/'+d+'.md' for d in sessions}|{'terms.md'},'清单不全')
check({p.stem for p in (data/'notes').glob('*.md')}==set(sessions),'有日期页未登记')
docs={}
for k,entry in files.items():
    f=data/k
    check(hashlib.sha256(f.read_bytes()).hexdigest()==entry['SHA256'],'文件变更 '+k)
    a=list(entries(f));docs[f.stem]=dict(a)
    check(a and len(a)==len(docs[f.stem])==int(entry['非空段']),'段号或数量错误 '+k)
    if f.stem=='terms':continue
    c=sessions[f.stem]
    check(entry['日期键']==f.stem and entry['类型']==c['status'],'日期或类型错误 '+k)
    check(entry['来源编号'].split()==c['ids'],'来源编号不符 '+k)
    check(entry['摘要可查日']==('' if c['local'] else c['cut']),'摘要截断日期不符 '+k)
    check(all(i.startswith('L' if c['local'] else 'W') for i,s in a),'正文标识不符 '+k)
    check(all(f.stem in catalog[w]['dates'] for w in c['ids']),'来源映射错误 '+k)
    if not c['local']:
        check(c['ids'] and c['cut']>=max(catalog[w]['date'] for w in c['ids']),'摘要截断日期错误 '+k)
for x in aliases:
    for q in x['refs']:
        if q in ['S','K','W','W7']:continue
        d,i=('terms',q[1:]) if q.startswith('词') else q.split(':')
        check('L'+i in docs[d],q)
targets={}
for f in root.rglob('*.md'):
    targets[f.resolve()]=f.read_text(encoding='utf8')
if (root.parent/'verify.py').is_file() and (root.parent/'VERSION').is_file():
    # 完整项目还需检查指南中的交叉锚点，不能只检查文件是否存在。
    for f in [*root.parent.glob('*.md'), *(root.parent/'docs').rglob('*.md')]:
        targets[f.resolve()]=f.read_text(encoding='utf8')
count=0
for f,t in targets.items():
    for u in re.findall(r'(?<!\\)\]\(([^)\n]+)\)',t):
        if u.startswith(('https://','http://')):continue
        link,_,anchor=u.partition('#')
        dest=(f.parent/link).resolve() if link else f
        check(dest.exists(),str(f)+' 链接 '+u)
        if anchor:check('id="'+anchor+'"' in targets.get(dest,''),u)
        count+=1
g=(root/'references/glossary.md').read_text(encoding='utf8')
check(not re.search(r'\|\s*线索\s*\|',g),'旧列仍存在')
check('险资' in run('--at','20260201:19'),'旧坐标失效')
check('一皇' in run('--at','词3'),'词表失效')
check('中芯国际' in run('--name','688981'),'代码检索失败')
check('20250124:L193' in run('一皇','--expand','--limit','500'),'扩展失效')
check('大直播' in run('--at','20260301:W1'),'补档缺段')
check('5272042405890848' in run('--source','S38'),'新浪索引错误')
run('--at','20260301:W1','--end','20260301',fail=True)
run('--at','20260322:16','--end','20260315',fail=True)
run('--at','20250906:W1','--end','20250906',fail=True)
check('日期待核' in run('--at','20250906:W1'),'存疑日期未标出')
run('--name','百岁山','--end','20251231',fail=True)
run('百岁山','--expand','--end','20251231',fail=True)
check('20260412:W' in run('B3','--kind','web','--start','20260401'),'公开摘要查询失败')
r=compute(data/'example.csv',datetime.date(2025,2,14))
check(r['bars']==45 and r['MA5']==142 and r['MA60'] is None and r['BBI']==138.875 and abs(r['J']-100*10/12)<.001,'演算失效')
print('OK',len(sessions),'个日期页，',len(catalog),'个来源，',len(aliases),'组名词，',count,'个内部链接。')
groups=dataset([])
print('OK 公开基础库',len(groups),'个主题，',sum(len(t['events']) for t in groups.values()),'条观点。')

