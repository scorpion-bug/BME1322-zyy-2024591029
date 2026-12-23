from pathlib import Path
import json,csv,hashlib,statistics as st,math,collections
out=Path(__file__).resolve().parent
batch='20261223-023939-477841'
src=out.parent/'results'/batch
def read(p):return list(csv.DictReader(p.open(encoding='utf-8-sig',newline='')))
def load(p):return json.loads(p.read_bytes())
def lines(p):return [json.loads(l) for l in p.read_text(encoding='utf8').splitlines()]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(name,rows):
 with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
manifest=load(src/'manifest.json')
diff=[k for k,h in manifest['hashes'].items() if not (out.parents[1]/k).exists() or digest(out.parents[1]/k)!=h]
rounds=read(src/'rounds.csv')
assert len(rounds)==12
allrows=[];terms=[];retr=[];calls=0;methods=['baseline','agent'];summary=[];groups=[]
for split,r,v in manifest['jobs']:
 name=f'{split}_{r:02}_{v}';p=src/name
 cfg=load(p/'config.json')
 assert cfg['live'] and cfg['model']=='deepseek-flash' and cfg['split']==split and not cfg['reuse_baseline'] and not cfg['reuse_graph']
 papers={f'P{i:02}' for i in (range(1,11) if split=='dev' else range(11,21))}
 ids={f'{pid}-C0{j}' for pid in papers for j in range(1,5)}
 keys={i+'_'+m for i in ids for m in methods}
 pred=lines(p/'predictions.jsonl')
 assert len(pred)==90 and {x['key'] for x in pred}==keys|{i+'_terms' for i in papers}
 assert all(x['live'] and x['model']==cfg['model'] for x in pred)
 calls+=sum(x['calls'] for x in pred)
 by={x['key']:x for x in pred}
 s=read(p/'support.csv');d=read(p/'details.csv')
 assert len(s)==len(d)==80 and {x['key'] for x in s}==keys
 details={x['case_id']+'_'+x['method']:x for x in d}
 gold={x['case_id']:x['final_error'] for x in read(out.parents[1]/'人工审核记录与修订参考标签/05_当前参考标签'/(split+'_gold.csv'))}
 for x in s:
  k=x['key'];a=details[k];b=by[k]
  assert x['label']==a['label']==b.get('result',{}).get('label','失败') and gold[x['case_id']]==a['gold']
  status={'失败':'无效','证据不足':'弃答'}.get(x['label'],'有效')
  assert int(a['correct'])==int(status=='有效' and (x['label']!='正确')==(a['gold']=='1'))
  allrows.append(dict(记录ID=name+'_'+k,集合=split,轮次=r,题号=x['case_id'],方法=x['method'],状态=status,问题=x['question'],复述=x['claim'],判断=x['label'],解释=x['reason'],引文=x['evidence'],标准含错=a['gold'],标准类型=a['gold_type'],判对=a['correct'],原有人工评价=a['human'],原评价编号=a['review_ids'],调用=b['calls'],Tokens=b['tokens'],秒=b['seconds'],来源=name+'/predictions.jsonl'))
 for m in methods:
  g=[x for x in allrows if x['集合']==split and x['轮次']==r and x['方法']==m]
  z,=[x for x in rounds if x['split']==split and int(x['round'])==r and x['method']==m]
  tp=sum(x['判对']=='1' and x['标准含错']=='1' for x in g)
  fp=sum(x['状态']=='有效' and x['判断']!='正确' and x['标准含错']=='0' for x in g)
  fn=sum(x['标准含错']=='1' for x in g)-tp
  for key,val in dict(tp=tp,fp=fp,fn=fn,accuracy=sum(int(x['判对']) for x in g)/40,f1=2*tp/(2*tp+fp+fn),tokens=sum(x['Tokens'] for x in g)).items():assert math.isclose(float(z[key]),val)
  groups.append(dict(集合=split,轮次=r,方法=m,准确率=z['accuracy'],精确率=z['precision'],召回率=z['recall'],F1=z['f1'],错误类型命中率=z['type_accuracy'],覆盖率=z['coverage'],弃答=int(float(z['abstain'])),无效=int(float(z['failed'])),每题Token=z['tokens_per_case'],每题秒=z['avg_seconds']))
 t=read(p/'term_scores.csv');h=read(p/'retrieval.csv')
 assert len(t)==10 and {x['paper_id'] for x in t}==papers and len(h)==120 and {(x['case_id'],x['method']) for x in h}=={(i,m) for i in ids for m in ['original','coach','dense']}
 terms.extend(dict(run=name,**x) for x in t);retr.extend(dict(run=name,**x) for x in h)
ledger=collections.defaultdict(list)
for x in lines(src/'usage.jsonl'):ledger[x['id']].append(x['cny'])
cost=read(src/'cost.csv')[0]
assert all(len(x)==2 for x in ledger.values()) and len(ledger)==calls==int(cost['requests']) and math.isclose(sum(x[-1] for x in ledger.values()),float(cost['estimated_cny']))
assert len(allrows)==len({x['记录ID'] for x in allrows})==480
for split in ['dev','test']:
 for m in methods:
  g=[x for x in allrows if x['集合']==split and x['方法']==m]
  count=lambda s:sum(x['状态']==s for x in g)
  matched=sum(x['原有人工评价']!='' for x in g)
  summary.append(dict(集合=split,方法=m,记录=len(g),有效=count('有效'),弃答=count('弃答'),无效=count('无效'),已有评价=matched,支持=sum(x['原有人工评价']=='1' for x in g),未匹配有效=count('有效')-matched))
save('01_逐轮指标',groups);save('02_评价覆盖',summary);save('03_测试集逐题',[x for x in allrows if x['集合']=='test']);save('04_开发集逐题',[x for x in allrows if x['集合']=='dev'])
save('05_术语逐篇',terms);save('06_检索逐题',retr)
save('07_原始结果校验',[dict(路径=str(f.relative_to(src)),字节=f.stat().st_size,SHA256=digest(f)) for f in sorted(src.rglob('*')) if f.is_file() and 'cache' not in f.parts])
print(summary,diff,len(manifest['hashes']))
