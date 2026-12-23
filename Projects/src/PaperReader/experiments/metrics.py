from experiment import *
from auto_evidence import evaluate

def div(x,y):return x/y if y else ''
def retrieval(folder):
 refs=collections.defaultdict(list)
 for x in csvread(data/'evidence.csv'):refs[x['item_id']].append((int(x['page']),norm(x['quote'])))
 rows=[]
 for p in sorted(folder.glob('*.retrieval.json')):
  for r in json.loads(p.read_bytes()):
   k=r.pop('case_id')
   for m,hits in r.items():
    ranks=[next((i for i,h in enumerate(hits,1) if page==int(h['page']) and q in norm(h['quote'])),0) for page,q in refs[k]]
    first=min(filter(bool,ranks),default=0)
    rows.append(dict(case_id=k,method=m,recall1=ranks.count(1)/len(ranks),recall4=sum(map(bool,ranks))/len(ranks),hit4=int(bool(first)),rr4=1/first if first else 0))
 require(len(rows)==120,'检索不完整')
 write(folder/'retrieval.csv',rows)
 write(folder/'retrieval_summary.csv',[dict(method=m,**{k:statistics.mean(x[k] for x in rows if x['method']==m) for k in ('recall1','recall4','hit4','rr4')}) for m in ['original','coach','dense']])

def report(folder,split,fixture=False):
 gold=data/(split+'_gold.csv')
 score(folder,gold,data/'terms_final.csv',fixture)
 if fixture:
  # Test the same reference checks without publishing simulated metrics.
  evaluate(folder,fixture=True)
 retrieval(folder)
 refs={x['case_id']:x for x in csvread(gold)}
 hist=collections.defaultdict(list)
 for x in csvread(archive/'人工反馈档案.csv'):hist[x['反馈指纹']].append(x)
 evidence={(x['case_id'],x['method']):x for x in csvread(folder/'reference_hits.csv')}
 details=[]
 for x in csvread(folder/'support.csv'):
  k=x['case_id'];g=refs[k];label=x['label']
  vals=[x[a].replace('\r\n','\n') for a in ['question','claim','label','reason','evidence']]
  old=[r for r in hist[sha(json.dumps(vals,ensure_ascii=False).encode())] if r['论文'].split('.')[0]==k[:3] and r['题号'] in ['',k]]
  votes={int(r['人工评价'] in ['支持','1']) for r in old}
  valid=label not in ('失败','证据不足','')
  yes=g['final_error']=='1'
  details.append(dict(**evidence[k,x['method']],label=label,gold=int(yes),gold_type=g['final_type'],correct=int(valid and (label!='正确')==yes),type_hit=int(yes and label==g['final_type']),human=next(iter(votes)) if valid and len(votes)==1 else '',review_ids='|'.join(r['记录号'] for r in old)))
 write(folder/'details.csv',details)
 stats=csvread(folder/'results.csv')
 for s in stats:
  group=[r for r in details if r['method']==s['method']]
  total=lambda k:sum(int(r[k]) for r in group)
  n=len(group);tn=total('correct')-int(s['tp'])
  votes=[r['human'] for r in group if r['human']!='']
  s.update(tn=tn,accuracy=total('correct')/n,type_accuracy=div(total('type_hit'),total('gold')),abstain_rate=int(s['abstain'])/n,invalid_rate=int(s['failed'])/n,located=div(total('located'),total('citations')),any_ref=total('any_hit')/n,all_ref=total('full_hit')/n,human_n=len(votes),matched_support=div(sum(votes),len(votes)),tokens_per_case=int(s['tokens'])/n if s['tokens'] else '')
  s.pop('support')
  for k in list(s):
   if k!='method' and s[k]!='':s[k]=float(s[k])
 terms=csvread(folder/'term_scores.csv')
 hits,pred,gold=[sum(int(r[k]) for r in terms) for k in ('hits','predicted','gold')]
 graph=[r for r in jsonl(folder/'predictions.jsonl') if r['method']=='terms']
 write(folder/'terms_summary.csv',[dict(hits=hits,predicted=pred,gold=gold,precision=div(hits,pred),recall=hits/gold,f1=2*hits/(pred+gold),macro_f1=statistics.mean(float(r['f1']) for r in terms),graph_tokens=sum(x['tokens'] for x in graph) if all(x['usageComplete'] for x in graph) else '',graph_seconds=sum(x['seconds'] for x in graph))])
 write(folder/'results.csv',stats)
 return stats
