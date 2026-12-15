"""离线检索 Markdown 纪要。只读正文段落，排除标题、研读题和来源链接。"""
from pathlib import Path
import argparse,datetime,html,json,re,sys,unicodedata
data=Path(__file__).resolve().parents[1]/'data'
def load(name):
    return json.loads((data/name).read_text(encoding='utf8'))
def norm(s):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',s).casefold())
def date(x):
    datetime.datetime.strptime(x,'%Y%m%d')
    if len(x)!=8:raise ValueError(x)
    return x
def entries(path):
    for s in path.read_text(encoding='utf8').splitlines():
        m=re.fullmatch(r'(?:### )?<a id="([LW]\d+)"></a> (.*)',s)
        if m:yield m[1],html.unescape(re.sub(r'\\([\\*_\[\]~|#\x60])',r'\1',m[2]))
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('text',nargs='*',help='同段全部命中')
    for k,h in [('name','昵称、正式名称或代码'),('at','日期:L段、日期:W段或词3'),('source','来源编号、整理人或篇名')]:p.add_argument('--'+k,help=h)
    p.add_argument('--start',type=date,default='19000101')
    p.add_argument('--end',type=date,default='99991231',help='限制日期，摘要同时限制资料页日期')
    p.add_argument('--limit',type=int,default=6)
    p.add_argument('--context',type=int,default=0)
    p.add_argument('--kind',choices=['all','local','web'],default='all')
    p.add_argument('--strict',action='store_true',help='排除只有文件日期或发布日期待核的资料')
    p.add_argument('--base-only',action='store_true',help='只查公开基础库，不读取本地增量')
    for x in ['oldest','full','expand']:p.add_argument('--'+x,action='store_true')
    a=p.parse_args()
    if a.start>a.end or a.limit<1 or a.context<0:p.error('检查日期、条数和上下文')
    if a.strict and a.end=='99991231':p.error('--strict 需指定 --end')
    if sum(map(bool,[a.name,a.at,a.text,a.source]))!=1:p.error('关键词、--name、--at、--source 四选一')
    from note_ledger import records
    added = [] if a.base_only else records()
    if a.source:
        k=norm(a.source);src=[w for w in load('sources.json') if a.start<=w['date']<=a.end and k in norm(w['key']+' '+w['speaker']+' '+w['title'])]
        for r in added:
            day=r["published"]
            if day and not a.start<=day<=a.end:continue
            if not day and (a.strict or a.start!="19000101" or a.end!="99991231"):continue
            if k in norm(" ".join(r[f] for f in ("key","title","source","author"))):
                src.append(dict(key=r["key"],date=day or "待核",speaker=r["author"],
                                title=r["title"],dates=[r["date"]],url=r["source"]))
        exact=[s for s in src if norm(s['key'])==k]
        if exact:src=exact
        for w in sorted(src,key=lambda x:x['date'],reverse=not a.oldest)[:a.limit]:
            print(w['key'],w['date'],w['speaker'],w['title'],','.join(w['dates']) or '目录项',w['url'])
        print('资料页命中',len(src));return
    terms=list(map(norm,a.text))
    if a.expand and len(terms)!=1:p.error('--expand 需要一个明确的别名')
    if (a.name or a.expand or (a.at and a.at.startswith('词'))) and (a.end!='99991231' or a.start!='19000101'):
        p.error('全期词表不能限时查询，请改用正文关键词')
    if a.name or a.expand:
        cards=load('aliases.json')
        key=norm(a.name or a.text[0])
        exact=[x for x in cards if key in map(norm,x['names'])]
        matches=exact or [x for x in cards if key in norm(x['meaning']+'、'+'、'.join(x['names']))]
        if not matches:p.error('词表未收录，请改用正文关键词')
        for x in matches:
            print('【'+x['level']+'】'+'、'.join(x['names'])+' → '+x['meaning']+'\n  '+x['note']+'  '+' / '.join(x['refs']))
        if a.name:return
        if len(exact)!=1:p.error('展开需要唯一精确词条')
        terms=[norm(s) for s in exact[0]['names'] if len(norm(s))>1]
        print('同组词仅用于召回，须按原语境复核。')
    sessions=load('sessions.json')
    extra={r["key"]:r for r in added}
    for key,r in extra.items():
        sessions[key]=dict(status="增量" if r["published"] else "资料日待核",
                            local=r["kind"]=="local",cut=r["published"] or "99999999")
    limited = a.start!='19000101' or a.end!='99991231'
    def ok(d):
        c=sessions[d]
        if limited and '待核' in c['status']:return False
        if a.strict and d not in extra and c['local']:return False
        day=extra[d]['date'] if d in extra else d
        return a.start<=day<=a.end and c['cut']<=a.end and (a.kind=='all' or c['local']==(a.kind=='local'))
    if a.at:
        m=re.fullmatch(r'(?:(\d{8}|N[0-9a-f]{16}):([LlWw]?)|词)(\d+)',a.at)
        if not m:p.error('示例 20260201:19、20260301:W1、词3')
        d=m[1] or '词'
        if limited and '待核' in sessions.get(d,{}).get('status',''):
            p.error('日期待核，排除于限时查询。可去掉日期范围单独核读。')
        if d!='词' and (d not in sessions or not ok(d)):p.error('日期无资料、筛选不符或材料尚未发布')
        want=(m[2] or 'L').upper()+m[3];dates=[d]
    else:dates=sorted(filter(ok,sessions),key=lambda d:(extra[d]['date'] if d in extra else d,sessions[d]['cut'],d),reverse=not a.oldest)
    count=0
    for d in dates:
        f=data/'terms.md' if d=='词' else data/'notes'/(d+'.md')
        items=list(extra[d]['paragraphs'].items()) if d in extra else list(entries(f))
        for i,(anchor,s) in enumerate(items):
            if a.at:
                if anchor!=want:continue
            else:
                v=norm(s)
                if not (any if a.expand else all)(t in v for t in terms):continue
            count+=1
            if count>a.limit:continue
            for j in range(max(0,i-a.context),min(len(items),i+a.context+1)):
                code,txt=items[j]
                loc='词'+code[1:] if d=='词' else d+':'+code
                if d in extra:loc+=f" {extra[d]['date']} {extra[d]['author']} {extra[d]['source']}"
                if '待核' in sessions.get(d,{}).get('status',''):loc+='（日期待核）'
                if not (a.full or a.at) and len(txt)>300:
                    start=0
                    if i==j:
                        t=norm(txt);idx=min([t.find(x) for x in terms if x in t] or [0])
                        start=max(0,next((z for z in range(0,len(txt),10) if len(norm(txt[:z]))>=idx),len(txt))-80)
                    txt=('…' if start else '')+txt[start:start+300]+('…' if len(txt)>start+300 else '')
                print(('> ' if i==j else '  ')+loc+' '+txt)
    if a.at and not count:p.error('没有该段。L 为原纪要，W 为公开摘要，空行无编号。')
    print(f'命中 {count} 段，列出 {min(count,a.limit)} 段。')
if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8')
    main()
