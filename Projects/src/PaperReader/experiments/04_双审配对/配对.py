from pathlib import Path
import csv,collections,json,re
d=Path(__file__).resolve().parent
a=d.parent/'03_双人盲审';b=d.parent/'02_反馈去重与匹配'
def read(f):
 with f.open(encoding='utf-8-sig',newline='') as s:return list(csv.DictReader(s))
def save(f,rows):
 with (d/f).open('w',encoding='utf-8-sig',newline='') as s:
  w=csv.DictWriter(s,list(rows[0]));w.writeheader();w.writerows(rows)
m=read(a/'管理员映射_勿发评审.csv')
u={r['反馈ID']:r for r in read(b/'04_全部独立反馈.csv')}
pairs={}
for role in 'AB':
 src,=d.glob('PaperReader-'+role+'-*.csv')
 rr=read(src)
 page=(a/('评审'+role+'.html')).read_text(encoding='utf8')
 stamp=re.search("stamp='([a-f0-9]+)'",page)[1]
 tasks={x['id']:x for x in json.loads(page.split('const rows=')[1].split(",role='")[0])}
 ids={x['盲号']:x['反馈ID'] for x in m if x['评审']==role}
 assert len(rr)==len(ids)==len(set(ids.values()))==153 and set(ids)==set(tasks)=={x['盲号'] for x in rr}
 for x in rr:
  assert (x['版本'],x['评审'],x['评分'],x['评价'])==(stamp,role,'1','支持')
  k=x['盲号'];i=ids[k];z=u[i];t=tasks[k]
  assert [z[j] for j in ['问题','复述','判断','解释','引文']]==[t['q'],t['claim'],t['label'],t['reason'],'\n'.join('p.'+p+' '+q for p,q in t['quotes'])]
  row=pairs.setdefault(i,dict(反馈ID=i,题号=z['题号'],方法=z['方法'],记录数=z['记录数'],历史类别=z['类别']))
  for c in ['盲号','评分','理由','修改时间UTC']:row[role+c]=x[c]
assert len(pairs)==153 and all(r['A评分']==r['B评分'] for r in pairs.values())
save('01_双审配对.csv',list(pairs.values()))
save('02_待裁决.csv',[dict(**u[i],本轮A='支持',本轮B='支持',早期双审='支持',后续逐条评价='解释不足',最终裁决='',裁决理由='') for i in pairs if u[i]['类别']=='评价冲突'])
rows=read(b/'05_逐条回填映射.csv')
for x in rows:
 i=x['反馈ID']
 x['暂定评分']=pairs[i]['A评分'] if x['类别']=='未匹配' else x['评价']
 x['处理']='待裁决' if x['类别']=='评价冲突' else '本轮双审' if i in pairs else '保留原评价' if i else '排除'
assert len(rows)==len({r['记录ID'] for r in rows})==400
save('03_逐条暂定回填.csv',rows)
summary=[]
for method in ['baseline','agent']:
 g=[x for x in rows if x['方法']==method and x['反馈ID']]
 n=len(g);yes=sum(x['暂定评分']=='1' for x in g);pending=sum(x['处理']=='待裁决' for x in g)
 summary.append(dict(方法=method,有效=n,支持=yes,不支持=n-yes-pending,待裁决=pending,最低支持率=f'{yes/n:.2%}',最高支持率=f'{(yes+pending)/n:.2%}'))
print(summary)
save('04_支持率范围.csv',summary)
