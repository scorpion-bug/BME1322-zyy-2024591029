from pathlib import Path
import csv,collections
d=Path(__file__).resolve().parent
src=d.parent/'04_双审配对'
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(name,rows):
 with (d/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
extra=read(d.parent/'02_反馈去重与匹配/03_已有评价缺双审凭据.csv')
conf=read(src/'02_待裁决.csv')
assert len(extra)==33 and len(conf)==2
changes={x['反馈ID']:'负责人确认两位评审均支持（聊天补录）' for x in extra}
for x in conf:
 x.update(最终裁决='支持',裁决理由='项目负责人确认本次核对后裁决支持')
 changes[x['反馈ID']]='负责人本轮裁决'
write('冲突裁决定稿.csv',[{k:x[k] for k in ('反馈ID','题号','最终裁决','裁决理由')} for x in conf])
rows=read(src/'03_逐条暂定回填.csv')
for x in rows:
 k=x['反馈ID']
 x.update(最终评分='1' if k in changes else x['暂定评分'],最终来源=changes.get(k,x['处理']))
 assert (x['最终评分'] in ('0','1'))==bool(k)
write('400条最终回填.csv',[{k:x[k] for k in ('记录ID','反馈ID','方法','轮次','题号','最终评分','最终来源')} for x in rows])
log=[]
for k,source in changes.items():
 g=[x for x in rows if x['反馈ID']==k]
 assert g and all(x['方法']=='agent' for x in g)
 log.append(dict(反馈ID=k,题号=g[0]['题号'],来源=source,最终评分=1,记录数=len(g)))
write('补录与变更.csv',log)
summary=[]
for m in ['baseline','agent']:
 for r in ['全部','1','2','3','4','5']:
  g=[x for x in rows if x['方法']==m and (r=='全部' or int(x['轮次'])==int(r)) and x['反馈ID']]
  n=len(g);yes=sum(int(x['最终评分']) for x in g)
  summary.append(dict(方法=m,轮次=r,有效=n,支持=yes,不支持=n-yes,支持率=f'{yes/n:.4%}'))
write('证据支持率.csv',summary)
print(summary[::6])

