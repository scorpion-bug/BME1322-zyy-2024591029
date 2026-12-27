import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from metrics import *
import datetime,tempfile,contextlib,io,math,shutil

def check():
 files=[*home.glob('*.py'),home/'runner.cjs',home/'node.exe',app/'semantic/model_quantized.onnx',app/'semantic/tokenizer.json',app/'semantic/local_e5.py',app/'paper-tools/paper.py',app/'chrome/content/zotero/paperLibrary.js',app/'chrome/content/zotero/paperCoach.js',archive/'文件校验清单.csv']
 for r in csvread(archive/'文件校验清单.csv'):
  f=archive/r['文件'];require(sha(f.read_bytes())==r['SHA256'],str(f));files.append(f)
 terms=csvread(data/'terms_final.csv');ev=csvread(data/'evidence.csv')
 require(len(terms)==120 and len(ev)==225,'参考条数不符')
 for split in ['dev','test']:
  qs=blind(split);gs=csvread(data/(split+'_gold.csv'))
  ids={p['case_id'] for p in qs}
  require(len(qs)==len(gs)==len(ids)==40 and ids=={g['case_id'] for g in gs} and all(g['final_error'] in ('0','1') for g in gs),'标签不匹配')
  require(all(x['question'] and x['claim'] and x['split']==split for x in qs),'盲题缺失')
  for i in paper_ids(split):
   pid=f'P{i:02}';f=pdf/(pid+'.pdf');files.append(f)
   ts=[x for x in terms if x['paper_id']==pid and x['split']==split and x['confirmed']=='1']
   es=[x for x in ev if x['paper_id']==pid and x['split']==split]
   expected={pid+f'-C0{j}' for j in range(1,5)}
   require(expected<=ids and len(ts)==len({t['term_id'] for t in ts})==6 and {x['item_id'] for x in es}==expected|{t['term_id'] for t in ts},pid)
   with pymupdf.open(f) as doc:require(all(1<=int(x['page'])<=len(doc) and x['quote'] for x in es),pid)
 print('PASS 20 PDFs / 80 questions / 120 terms / 225 references')
 return {str(f.relative_to(app)):sha(f.read_bytes()) for f in files}

def aggregate(dst):
 rows=[]
 for p in sorted(dst.glob('*/results.csv')):
  split,r,v=p.parent.name.split('_')
  for s in csvread(p):rows.append(dict(split=split,round=r,variant=v,**s))
 if not rows:return
 write(dst/'rounds.csv',rows)
 summary=[]
 for split,v,m in sorted({(x['split'],x['variant'],x['method']) for x in rows}):
  group=[x for x in rows if (x['split'],x['variant'],x['method'])==(split,v,m)]
  for k in list(group[0])[4:]:
   a=[float(x[k]) for x in group if x[k]!=''];n=len(a)
   if not n:continue
   avg=statistics.mean(a);sd=statistics.stdev(a) if n>1 else ''
   margin=2.776445*sd/math.sqrt(5) if n==5 else None
   summary.append(dict(split=split,variant=v,method=m,metric=k,rounds=n,mean=avg,sd=sd,low95=avg-margin if n==5 else '',high95=avg+margin if n==5 else ''))
 write(dst/'summary.csv',summary)
 for name in ['terms_summary','retrieval_summary']:
  items=[dict(run=p.parent.name,**x) for p in sorted(dst.glob('*/'+name+'.csv')) for x in csvread(p)]
  if items:write(dst/(name+'.csv'),items)
 ledger=dst/'usage.jsonl'
 if ledger.exists():
  costs={x['id']:x['cny'] for x in jsonl(ledger)}
  write(dst/'cost.csv',[dict(requests=len(costs),estimated_cny=sum(costs.values()))])

def main():
 p=argparse.ArgumentParser()
 p.add_argument('mode',choices=['check','offline','live','resume','rescore'],default='offline',nargs='?')
 p.add_argument('--id');p.add_argument('--budget',type=float)
 p.add_argument('--rounds',type=int,default=5,choices=range(1,11))
 p.add_argument('--split',choices=['dev','test','both'],default='both')
 p.add_argument('--ablation',action='store_true')
 a=p.parse_args();hashes=check()
 if a.mode=='check':return
 live=a.mode!='offline'
 now=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
 root=home/('results' if live else 'offline')
 if a.mode in ['resume','rescore']:
  require(a.id and re.fullmatch(r'\d{8}-\d{6}-\d{6}',a.id),'--id 需要批次名')
  dst=root/a.id;plan=json.loads((dst/'manifest.json').read_bytes())
  require(plan['hashes']==hashes,'文件已变化，禁止混跑')
 else:
  dst=root/now
  jobs=[(s,r,v) for s in ['dev','test'] if a.split in [s,'both'] for r in range(1,(a.rounds if live and s=='test' else 1)+1) for v in (['full','retrieval','graph'] if a.ablation else ['full'])]
  plan=dict(jobs=jobs,hashes=hashes,live=live,model='deepseek-flash',python=sys.version,node=subprocess.check_output([str(home/'node.exe'),'-v']).decode().strip())
 if live and a.mode!='rescore':
  print('计划',plan['jobs'],'每组 40 题，向 DeepSeek 发送论文、问题和复述，可能计费。')
  budget=a.budget or float(input('输入整个批次的累计估算限额（元，非服务商硬上限） '))
  require(math.isfinite(budget) and budget>0 and input(f'按内置估算价限制至 {budget} 元，确认发送请输入 YES ')=='YES','取消')
  os.environ['DEEPSEEK_API_KEY']=os.getenv('DEEPSEEK_API_KEY') or getpass.getpass('DeepSeek API Key: ').strip()
  require(os.environ['DEEPSEEK_API_KEY'],'密钥为空')
 else:budget=0
 if a.mode in ['live','offline']:
  dst.mkdir(parents=True);(dst/'manifest.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding='utf8')
 print(dst,flush=True)
 with contextlib.ExitStack() as stack:
  work=dst if live else Path(stack.enter_context(tempfile.TemporaryDirectory(dir=home)))
  for split,r,v in plan['jobs']:
   name=f'{split}_{r:02}_{v}';folder=work/name
   print(name,flush=True)
   if a.mode=='rescore' and not (folder/'support.csv').exists():continue
   if a.mode!='rescore':
    run(argparse.Namespace(folder=folder,split=split,n=40,variant=v,model=plan['model'],live=live,budget=budget,approved=True,reuse_graph=False,reuse_baseline=False))
   with contextlib.redirect_stdout(io.StringIO()):report(folder,split,not live)
   if live:aggregate(dst)
   else:
    aggregate(work)
    for f in folder.glob('retrieval*.csv'):shutil.copyfile(f,dst/(name+'_'+f.name))
 print('PASS',dst)
if __name__=='__main__':main()

