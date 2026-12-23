from pathlib import Path
import csv,json,hashlib,random,re
d=Path(__file__).resolve().parent
root=d.parents[1]
src=d.parent/'02_反馈去重与匹配'
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
gold={r['case_id']:r for r in read(root/'人工审核记录与修订参考标签/05_当前参考标签/test_gold.csv')}
items=read(src/'02_待评价独立反馈.csv')
conf={r['反馈ID'] for r in read(src/'07_冲突裁决依据.csv')}
assert len(items)==len(set(x['反馈ID'] for x in items))==153 and len(conf)==2 and conf<set(x['反馈ID'] for x in items)
assert not set(x['反馈ID'] for x in items)&set(x['反馈ID'] for x in read(src/'03_已有评价缺双审凭据.csv'))
mapping=[]
for role in 'AB':
 rows=[]; order=items.copy();random.Random('20261223-'+role).shuffle(order)
 for i,x in enumerate(order,1):
  key=role+str(i).zfill(3);pid=x['题号'][:3];g=gold[x['题号']]
  assert (root/'课程论文'/(pid+'.pdf')).is_file()
  quotes=[re.fullmatch(r'p\.(\d+) (.+)',s).groups() for s in x['引文'].splitlines()]
  assert quotes
  rows.append(dict(id=key,pid=pid,q=x['问题'],claim=x['复述'],label=x['判断'],reason=x['解释'],quotes=quotes,ref=g['final_type']+' · '+g['reason']))
  mapping.append(dict(评审=role,盲号=key,反馈ID=x['反馈ID'],题号=x['题号'],历史冲突=int(x['反馈ID'] in conf)))
 data=json.dumps(rows,ensure_ascii=False).replace('<',r'\u003c')
 stamp=hashlib.sha256(data.encode()).hexdigest()[:16]
 html=(d/'template.txt').read_text(encoding='utf8').replace('__ROLE__',role).replace('__STAMP__',stamp).replace('__DATA__',data)
 assert all(k not in html for k in ['baseline','agent','历史冲突','原有人工评价','反馈ID'])
 (d/('评审'+role+'.html')).write_text(html,encoding='utf8')
with (d/'管理员映射_勿发评审.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,list(mapping[0]));w.writeheader();w.writerows(mapping)
