from pathlib import Path
import sys,getpass,os,json,argparse
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parent))
from metrics import *
src=home/'results/20261223-023939-477841'
dst=d/'test5'
dst.mkdir(exist_ok=True)
for f,h in json.loads((src/'manifest.json').read_bytes())['hashes'].items():
 require(sha((app/f).read_bytes())==h,f)
plan=dict(source=src.name,budget=8.15,variants=['retrieval','graph'],seed='same round baseline and terms only',script=sha(Path(__file__).read_bytes()))
mp=dst/'manifest.json'
if mp.exists():require(json.loads(mp.read_bytes())==plan,'plan mismatch')
else:mp.write_text(json.dumps(plan,indent=2))
if __name__=='__main__':
 os.environ['DEEPSEEK_API_KEY']=getpass.getpass('DeepSeek key: ').strip()
 require(os.environ['DEEPSEEK_API_KEY'],'No key')
 for r in range(1,6):
  base=src/f'test_{r:02}_full'
  prior=jsonl(base/'predictions.jsonl')
  for v in plan['variants']:
   f=dst/f'test_{r:02}_{v}'
   print(f.name,flush=True)
   f.mkdir(exist_ok=True)
   cfg=json.loads((base/'config.json').read_bytes())
   cfg.update(variant=v,reuse_baseline=True,reuse_graph=True)
   cp=f/'config.json'
   if not cp.exists():cp.write_text(json.dumps(cfg,indent=2))
   seed=[x for x in prior if x['method'] in ('terms','baseline')]
   assert len(seed)==50 and all(x['live'] for x in seed)
   pp=f/'predictions.jsonl'
   if not pp.exists():pp.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in seed),encoding='utf8')
   assert jsonl(pp)[:50]==seed
   if len(jsonl(pp))<90:
    run(argparse.Namespace(folder=f,variant=v,reuse_baseline=True,reuse_graph=True,split='test',n=40,live=True,approved=True,model=cfg['model'],budget=8.15))
   report(f,'test')
 print('PASS')
