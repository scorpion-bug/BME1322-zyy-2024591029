"""Score reference overlap separately from entailment. Never write human verdicts."""
from audit import pdf,csvread,write,data,norm,Path,sys,re,pymupdf,json

def evaluate(folder,fixture=False):
    config=json.loads((folder/'config.json').read_text())
    if not config['live'] and not fixture:raise ValueError('模拟结果不能评分')
    ref={}
    for g in csvread(data/'evidence.csv'):
        if g['split']==config['split'] and '-C' in g['item_id']:
            ref.setdefault(g['item_id'],[]).append((int(g['page']),norm(g['quote'])))
    rows=csvread(folder/'support.csv')
    ids=sorted(ref)[:config['n']]
    if len(ids)!=config['n'] or len(rows)!=2*len(ids) or {(s['case_id'],s['method']) for s in rows}!={(k,m) for k in ids for m in ('agent','baseline')}:
        raise ValueError('缺少配对或重复的输出')
    out=[];pages={}
    for r in rows:
        k=r['case_id']
        cites=[(int(p),norm(q)) for p,q in re.findall(r'^p\.(\d+) (.+)$',r['evidence'],re.M)]
        if len(cites)!=len(r['evidence'].splitlines()):raise ValueError('无法解析 '+k)
        located=0
        for page,text in cites:
            key=(k[:3],page)
            if key not in pages:
                with pymupdf.open(pdf/(k[:3]+'.pdf')) as doc:
                    pages[key]=[norm(doc[page-1].get_text(sort=s)) for s in (False,True)] if 1<=page<=len(doc) else []
            located+=int(bool(text) and any(text in t for t in pages[key]))
        hits=sum(any(page==p and q in t for p,t in cites) for page,q in ref[k])
        out.append(dict(case_id=k,method=r['method'],ref_hits=hits,ref_count=len(ref[k]),any_hit=int(hits>0),
            full_hit=int(hits==len(ref[k])),located=located,citations=len(cites),
            flag='无引文' if not cites else '页码待查' if located<len(cites) else '原句未完全匹配' if hits<len(ref[k]) else '完整命中'))
    write(folder/'reference_hits.csv',out)
    for m in ('baseline','agent'):
        group=[r for r in out if r['method']==m]
        print(m,'同页原句至少命中 / 全部命中 / 总题数',sum(r['any_hit'] for r in group),sum(r['full_hit'] for r in group),len(group),'PDF定位',sum(r['located'] for r in group),'/',sum(r['citations'] for r in group))
if __name__=='__main__': evaluate(Path(sys.argv[1]))


