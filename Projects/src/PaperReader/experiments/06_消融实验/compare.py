from pathlib import Path
import csv,json,statistics as st,collections,math
d=Path(__file__).resolve().parent
src=d.parent/'results/20261223-023939-477841'
dst=d/'test5'
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def lines(p):return [json.loads(x) for x in p.read_text(encoding='utf8').splitlines()]
def save(n,rows):
 with (d/n).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
methods=['baseline','retrieval','graph','full']
metrics='accuracy precision recall f1 type_accuracy coverage invalid_rate abstain_rate tokens_per_case avg_seconds any_ref all_ref located'.split()
rows=[];tasks=[];ci=[]
for r in range(1,6):
 base=src/f'test_{r:02}_full'
 config=json.loads((base/'config.json').read_bytes())
 seed=[x for x in lines(base/'predictions.jsonl') if x['method']!='agent']
 for v in methods:
  p=base if v in ('baseline','full') else dst/f'test_{r:02}_{v}'
  if not (p/'terms_summary.csv').exists():continue
  m='baseline' if v=='baseline' else 'agent'
  cfg=json.loads((p/'config.json').read_bytes())
  assert all(cfg[k]==config[k] for k in ['input_sha256','files','model','temperature','thinking','split','live','n'])
  pred=lines(p/'predictions.jsonl')
  if p!=base:assert pred[:50]==seed and cfg['variant']==v
  g=[x for x in pred if x['method']==m]
  assert len(g)==len({x['case_id'] for x in g})==40
  if p!=base:
   for x in g:
    if x.get('result'):
     assert x['result']['variant']==v
     assert any(t['step']=='论文知识网' for t in x['result']['trace'])==(v=='graph')
   tasks.extend(g)
  z,=[x for x in read(p/'results.csv') if x['method']==m]
  rows.append(dict(method=v,round=r,**{k:float(z[k]) for k in metrics},calls=int(float(z['calls'])),failed=int(float(z['failed'])),abstain=int(float(z['abstain']))))
save('逐轮比较.csv',rows)
ledger=collections.defaultdict(list)
for x in lines(dst/'usage.jsonl'):ledger[x['id']].append(x['cny'])
total=sum(x[-1] for x in ledger.values())
print('completed',len(tasks),len(ledger),total)
if len(tasks)!=400:raise SystemExit
assert sum(x['calls'] for x in tasks)==len(ledger) and all(len(v)==2 for v in ledger.values())
save('费用.csv',[dict(新增诊断=len(tasks),新增请求=len(ledger),新增估算元=round(total,6),累计估算元=round(total+float(read(src/'cost.csv')[0]['estimated_cny']),6))])
for v in methods:
 g=[x for x in rows if x['method']==v]
 ci.append(dict(method=v,**{k:st.mean(x[k] for x in g) for k in metrics},f1_sd=st.stdev(x['f1'] for x in g),failed=sum(x['failed'] for x in g),abstain=sum(x['abstain'] for x in g)))
save('四组均值.csv',ci)
print(*ci,sep='\n')


def paired(v):
 return {(r,x['case_id']):x for r in range(1,6) for x in lines(dst/f'test_{r:02}_{v}'/'predictions.jsonl') if x['method']=='agent'}
a,b=paired('retrieval'),paired('graph')
def hits(x):return next((z['hits'] for z in x.get('result',{}).get('trace',[]) if z['step']=='融合检索'),None)
def label(x):return x.get('result',{}).get('label','无效')
pairs=[]
for (r,k),x in a.items():
 y=b[r,k];h,j=hits(x),hits(y)
 pairs.append(dict(轮次=r,题号=k,检索组片段=str(h),图谱组片段=str(j),排序或集合变化=int(h!=j) if h and j else '',集合变化=int(set(h)!=set(j)) if h and j else '',首次请求变化=int(x['requests'][0]['sha256']!=y['requests'][0]['sha256']),检索组判断=label(x),图谱组判断=label(y),判断变化=int(label(x)!=label(y))))
save('图谱逐题对照.csv',pairs)
print({k:collections.Counter(x[k] for x in pairs) for k in ('排序或集合变化','集合变化','首次请求变化','判断变化')})
