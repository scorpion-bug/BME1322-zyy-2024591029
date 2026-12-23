from audit import *
import subprocess,hashlib,argparse,statistics,getpass
os.chdir(Path(__file__).resolve().parent)
def sha(b):return hashlib.sha256(b).hexdigest()
def jsonl(p):return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines()]
def require(ok,msg):
 if not ok:raise SystemExit(msg)
def paper_ids(split):
 return {'dev':range(1,11),'test':range(11,21),'extra':range(21,22)}[split]
def run(a):
 require(a.n<=len(paper_ids(a.split))*4,'Too many cases')
 questions=blind(a.split)
 ids=[f'P{i:02}' for i in paper_ids(a.split)]
 questions.sort(key=lambda x:x['case_id'])
 require([q['case_id'] for q in questions]==[p+f'-C0{i}' for p in ids for i in range(1,5)],'IDs')
 for q in questions:require(set(q)==set('case_id paper_id question claim split'.split()) and q['split']==a.split and q['paper_id']==q['case_id'][:3],'input is not blind')
 questions=questions[:a.n]
 sys.path.insert(0,str(app/'paper-tools'))
 from paper import extract
 payload=[dict(pid=p,text=extract(str(pdf/(p+'.pdf')))['text'],questions=[q for q in questions if q['paper_id']==p]) for p in ids if any(q['paper_id']==p for q in questions)]
 raw=json.dumps(payload,ensure_ascii=False).encode()
 cfg=dict(version='local-source-sha256',variant=a.variant,reuse_baseline=bool(a.reuse_baseline),reuse_graph=bool(a.reuse_graph),split=a.split,n=a.n,model=a.model,live=a.live,temperature=0,thinking='disabled',input_sha256=sha(raw),node=subprocess.check_output([str(home/'node.exe'),'-v']).decode().strip(),files={p.name:sha(p.read_bytes()) for p in [Path('runner.cjs'),Path(__file__),app/'paper-tools/paper.py',app/'semantic/local_e5.py',Path('semantic_index.py'),*[app/'chrome/content/zotero'/f for f in ['paperCoach.js','paperLibrary.js']]]})
 a.folder.mkdir(exist_ok=True,parents=True);cfgfile=a.folder/'config.json'
 if cfgfile.exists():require(json.loads(cfgfile.read_text())==cfg,'配置变化，请另建目录')
 else:require(not (a.folder/'predictions.jsonl').exists(),'旧输出目录');cfgfile.write_text(json.dumps(cfg,indent=2))
 if a.live and not a.approved:
  print('发送论文片段、问题与复述至 DeepSeek，最多' if a.reuse_baseline else '发送全文、问题、复述至 DeepSeek，最多',a.n*(7 if a.reuse_baseline else 8)+4*len(payload),'次请求，可能收费。预算（元）',a.budget)
  require(input('确认材料允许发送并同意计费，输入 YES: ')=='YES','取消')
  if not os.getenv('DEEPSEEK_API_KEY'):os.environ['DEEPSEEK_API_KEY']=getpass.getpass('DeepSeek key: ')
  require(bool(os.environ['DEEPSEEK_API_KEY']),'缺少密钥')
 from semantic_index import Encoder,sentences
 encoder=Encoder()
 for paper in payload:
  local=encoder.rank(sentences(paper['text']),paper['questions'],a.folder.parent/'cache')
  paper['dense']={q['case_id']:ids for q,ids in zip(paper['questions'],local['ranks'])}
  require(all(paper['dense'].values()),'No eligible E5 passages')
 raw=json.dumps(payload,ensure_ascii=False).encode()
 subprocess.run([str(home/'node.exe'),'runner.cjs',str(app),str(a.folder),'live' if a.live else 'mock',a.model,a.variant,str(a.budget)],input=raw,check=True)
 predictions=jsonl(a.folder/'predictions.jsonl')
 require(len(predictions)==a.n*2+len(payload),'incomplete')
 review=a.folder/'support.csv'
 if not review.exists():
  qs={q['case_id']:q for q in questions}
  write(review,[dict(key=r['key'],case_id=r['case_id'],method=r['method'],question=qs[r['case_id']]['question'],claim=qs[r['case_id']]['claim'],label=z.get('label','失败'),reason=z.get('reason',''),evidence='\n'.join(f"p.{e['page']} {e['quote']}" for e in z.get('evidence',[])),support_ok='',reviewer='') for r in predictions if r['method']!='terms' for z in [r.get('result',{})]])
def score(folder,gold,terms,fixture=False):
 cfg=json.loads((folder/'config.json').read_text())
 require(cfg['live'] or fixture,'模拟运行不可评分')
 pred=jsonl(folder/'predictions.jsonl')
 ids=[f'P{i:02}-C0{j}' for i in paper_ids(cfg['split']) for j in range(1,5)][:cfg['n']]
 expected={i+'_'+m for i in ids for m in ['agent','baseline']}|{i[:3]+'_terms' for i in ids}
 require(len(pred)==len(expected) and {x['key'] for x in pred}==expected and all(x['live']==cfg['live'] and x['model']==cfg['model'] for x in pred),'缺少配对或混合运行')
 reviews=csvread(folder/'support.csv');sup={r['key']:r['support_ok'].strip() for r in reviews}
 require(len(sup)==len(reviews)==len(ids)*2,'证据评分行重复或缺失')
 labels=csvread(gold);g={x['case_id']:x['final_error'] for x in labels}
 require(len(g)==len(labels) and all(g.get(i) in ['0','1'] for i in ids),'请先定稿 final_error')
 stats=[]
 for m in ['baseline','agent']:
  rows=[x for x in pred if x['method']==m];tp=fp=fn=abst=fail=valid=supported=0;pending=False
  for x in rows:
   label=x.get('result',{}).get('label');yes=g[x['case_id']]=='1';ok=label not in [None,'证据不足'];positive=ok and label!='正确'
   tp+=positive and yes;fp+=positive and not yes;fn+=yes and not positive;abst+=label=='证据不足';fail+=label is None
   if ok:
    valid+=1;v=sup[x['key']];pending|=v not in ('1','0');supported+=v=='1'
  n=len(rows);div=lambda x,y:x/y if y else ''
  stats.append(dict(method=m,n=n,tp=tp,fp=fp,fn=fn,abstain=abst,failed=fail,coverage=valid/n,precision=div(tp,tp+fp),recall=div(tp,tp+fn),f1=div(2*tp,2*tp+fp+fn),support='待核' if pending else div(supported,valid),calls=sum(x['calls'] for x in rows),tokens=sum(x['tokens'] for x in rows) if all(x['usageComplete'] for x in rows) else '',avg_seconds=statistics.mean(x['seconds'] for x in rows)))
 write(folder/'results.csv',stats)
 if terms:
  ref=csvread(terms);trows=[]
  for x in pred:
   if x['method']!='terms':continue
   group=[t for t in ref if t['paper_id']==x['case_id']]
   require(group and all(t['confirmed']=='1' for t in group),'术语未确认')
   aliases={}
   for i,t in enumerate(group):
    for w in [t['term'],*re.split('[;；|]',t['aliases'])]:
     if norm(w):
      require(aliases.get(norm(w),i)==i,'重叠别名');aliases[norm(w)]=i
   words={norm(w) for w in x.get('terms',[])};hit=len({aliases[w] for w in words if w in aliases})
   trows.append(dict(paper_id=x['case_id'],hits=hit,predicted=len(words),gold=len(group),f1=2*hit/(len(words)+len(group))))
  write(folder/'term_scores.csv',trows);print('Macro term F1',statistics.mean(x['f1'] for x in trows))
 print(stats)
 if not fixture:
  from auto_evidence import evaluate
  evaluate(folder)

def blind(split):
 return [{k:x[k] for k in 'case_id paper_id question claim split'.split()} for x in csvread(archive/'01_人工首审'/(split+'_blind.csv'))]


