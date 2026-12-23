from pathlib import Path
import json, csv, hashlib, collections, re
out=Path(__file__).resolve().parent
exp=out.parent
root=exp.parent
raw=exp/'results/20261223-023939-477841'
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def save(name,rows):
 with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def fp(vals):return hashlib.sha256(json.dumps(vals,ensure_ascii=False).encode()).hexdigest()
def fields(r):return [r[k].replace('\r\n','\n') for k in '问题 复述 判断 解释 引文'.split()]
rows=read(exp/'01_实验结果整理/03_测试集逐题.csv')
archives=read(root/'人工审核记录与修订参考标签/人工反馈档案.csv')
assert len(rows)==400 and len(archives)==504
idx=collections.defaultdict(list)
for a in archives:idx[a['论文'].split('.')[0],a['反馈指纹']].append(a)
refs={}
for p in raw.glob('test_*/reference_hits.csv'):
 for r in read(p):refs[p.parent.name+'_'+r['case_id']+'_'+r['method']]=r
groups=collections.defaultdict(list);mapping=[];unique=[];links=[];pending=[];secondary=[];totals=[]
for r in rows:
 if r['状态']=='有效':groups[r['题号'],fp(fields(r))].append(r)
 else:mapping.append(dict(记录ID=r['记录ID'],反馈ID='',方法=r['方法'],轮次=r['轮次'],题号=r['题号'],类别=r['状态'],评价='',历史编号=''))
for (case,h),group in sorted(groups.items()):
 r=group[0];uid='F'+fp([case,h])[:12]
 matches=[a for a in idx[case[:3],h] if a['题号'] in ('',case)]
 votes={int(a['人工评价'] in ('1','支持')) for a in matches}
 vote=str(next(iter(votes))) if len(votes)==1 else ''
 ab=[a for a in matches if a['来源']=='双审裁决' and a['A评分'] in ('0','1') and a['B评分'] in ('0','1')]
 status='评价冲突' if len(votes)>1 else '已双审' if ab else '仅逐条评价' if any(a['来源']=='逐条导出' for a in matches) else '仅统一确认' if matches else '未匹配'
 ids='|'.join(a['记录号'] for a in matches)
 for a in matches:links.append(dict(反馈ID=uid,**a))
 for x in group:
  assert x['原有人工评价']==vote and fields(x)==fields(r)
  mapping.append(dict(记录ID=x['记录ID'],反馈ID=uid,方法=x['方法'],轮次=x['轮次'],题号=case,类别=status,评价=vote,历史编号=ids))
 ref=refs[r['记录ID']]
 assert all(all(refs[x['记录ID']][k]==ref[k] for k in ['located','citations','ref_hits','ref_count']) for x in group)
 body=dict(反馈ID=uid,题号=case,问题=r['问题'],复述=r['复述'],判断=r['判断'],解释=r['解释'],引文=r['引文'])
 unique.append(dict(**body,方法=r['方法'],记录数=len(group),类别=status,评价=vote,历史编号=ids,已定位=ref['located'],引文数=ref['citations'],命中参考=ref['ref_hits'],参考数=ref['ref_count'],指纹=h))
 if not vote:pending.append(body)
 elif not ab:secondary.append(dict(**body,来源类别=status))
assert len(mapping)==len({x['记录ID'] for x in mapping})==400 and len(unique)==len({x['反馈ID'] for x in unique})
for method in ['baseline','agent','合计']:
 g=[x for x in unique if method in ('合计',x['方法'])]
 for cat in ['已双审','仅逐条评价','仅统一确认','评价冲突','未匹配','全部有效']:
  a=[x for x in g if cat in ('全部有效',x['类别'])]
  n=sum(x['记录数'] for x in a)
  totals.append(dict(方法=method,类别=cat,原记录=n,独立反馈=len(a),合并重复=n-len(a)))
print(totals)
save('01_覆盖统计',totals);save('02_待评价独立反馈',pending);save('03_已有评价缺双审凭据',secondary)
save('04_全部独立反馈',unique);save('05_逐条回填映射',sorted(mapping,key=lambda x:x['记录ID']));save('06_人工评价匹配依据',links)
print(collections.Counter((x['已定位']==x['引文数'],x['命中参考']==x['参考数']) for x in unique if not x['评价']))
conflicts={x['反馈ID'] for x in unique if x['类别']=='评价冲突'}
save('07_冲突裁决依据',[x for x in links if x['反馈ID'] in conflicts])
save('08_无历史匹配',[x for x in pending if x['反馈ID'] not in conflicts])
assert len(read(out/'05_逐条回填映射.csv'))==400
assert sum(x['记录数'] for x in unique)==390
assert {x['反馈ID'] for x in pending+secondary}=={x['反馈ID'] for x in unique if x['类别']!='已双审'}
