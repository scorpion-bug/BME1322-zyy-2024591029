from pathlib import Path
import math,csv,os,itertools,statistics,base64
import numpy as np
from scipy.stats import binomtest
d=Path(__file__).resolve().parent
os.chdir(d)
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
M=['baseline','retrieval','graph','full']
names=['Baseline','Retrieval','Retrieval + graph','Full']
avg=read(d/'means.csv')
records=read(d/'decisions.csv')
assert len(records)==800
def check_human_feedback():
    votes = read(d/'final_support_records.csv')
    scores = {(r['variant'],r['round'],r['case_id']): r['support']
              for r in records if r['variant'] in ('baseline','full')}
    assert len(scores) == len(votes) == 400
    unique = {}
    for row in votes:
        group = {'baseline':'baseline','agent':'full'}[row['方法']]
        score = row['最终评分']
        assert scores.pop((group,row['轮次'],row['题号'])) == score
        uid = row['反馈ID']
        assert bool(uid) == bool(score)
        if uid:
            assert score in ('0','1')
            assert unique.setdefault(uid,score) == score
    assert not scores
    summary = read(d/'support.csv')
    expected = {(m,r) for m in ('agent','baseline') for r in ('全部','1','2','3','4','5')}
    for item in summary:
        group, rnd = item['方法'], item['轮次']
        expected.remove((group,rnd))
        vals = [int(x['最终评分']) for x in votes if x['方法']==group and x['反馈ID']
                and rnd in ('全部',x['轮次'])]
        n, yes = len(vals), sum(vals)
        assert (n,yes,n-yes) == tuple(int(item[k]) for k in ('有效','支持','不支持'))
        assert item['支持率'] == f'{yes/n:.4%}'
    assert not expected
    assert len(unique)==228 and sum(map(int,unique.values()))==225
    print('PASS human feedback: 228 unique, 225 supported, 390 valid responses')

check_human_feedback()
terms = [row for row in read(d/'terms.csv') if row['run'].startswith('test_')]
assert len(terms)==5
for row in terms:
    h,p,g = (int(row[k]) for k in ('hits','predicted','gold'))
    for key,x in [('precision',h/p),('recall',h/g),('f1',2*h/(p+g))]:
        assert math.isclose(float(row[key]),x,abs_tol=1e-8)
print('PASS term counts and scores')

X=np.zeros((4,10,5,4,12))
ids=[f'P{i:02}-C0{j}' for i in range(11,21) for j in range(1,5)]
for k,v in enumerate(M):
 for r in range(5):
  rows=sorted([x for x in records if x['variant']==v and int(x['round'])==r+1],key=lambda x:x['case_id'])
  assert [x['case_id'] for x in rows]==ids
  for i,x in enumerate(rows):
   label=x['label'];ok=label not in ('证据不足','失败','');pos=ok and label!='正确';g=int(x['gold'])
   h=x['support']
   if k in (0,3):assert bool(h)==ok
   X[k,i//4,r,i%4]=[pos*g,pos*(1-g),(not pos)*g,int(x['correct']),ok,1,int(x['type_hit']),g,int(h or 0),bool(h),int(x['full_hit']),int(x['any_hit'])]
assert np.all(X[...,7]==X[0,:,0,:,7][:,None,:])
Y=X.sum(axis=3)
w=np.random.default_rng(20261223).multinomial(10,[.1]*10,50000)
swap=np.array(list(itertools.product([0,1],repeat=10)))
def apply(w,y):return (w@y.reshape(10,-1)).reshape(-1,5,12)
def score(z,m):
 i,j={'accuracy':(3,5),'coverage':(4,5),'type_accuracy':(6,7),'support':(8,9),'all_ref':(10,5),'any_ref':(11,5),'recall':(0,7),'f1':(0,7)}[m]
 if m=='support':return z[:,:,8].sum(1)/z[:,:,9].sum(1)
 num,den=z[:,:,i],z[:,:,j]
 if m=='f1':num,den=2*num,den+num+z[:,:,1]
 return np.divide(num,den,out=np.full_like(num,np.nan),where=den>0).mean(1)
def ci(x):return np.nanpercentile(x,[2.5,97.5])
def point(k,m):return score(Y[k].sum(0)[None],m)[0]
stats=[];tests=[];boot={}
for k,v in enumerate(M):
 z=apply(w,Y[k])
 for m in ['f1','accuracy','recall','type_accuracy','coverage','all_ref','any_ref']+(['support'] if k in (0,3) else []):
  b=boot[k,m]=score(z,m);lo,hi=ci(b);val=point(k,m)
  if m!='support':assert abs(val-float(avg[k][m]))<1e-8,(v,m,val)
  stats.append(dict(method=v,metric=m,estimate=val,low95=lo,high95=hi,n_valid=int(np.isfinite(b).sum())))
for i,j in [(3,0),(3,2),(2,1),(1,0)]:
 x,y=apply(swap,Y[i])+apply(1-swap,Y[j]),apply(swap,Y[j])+apply(1-swap,Y[i])
 for m in ['f1','accuracy','type_accuracy','coverage','all_ref']+(['support'] if j==0 and i==3 else []):
  delta=point(i,m)-point(j,m);lo,hi=ci(boot[i,m]-boot[j,m])
  p=np.mean(abs(score(x,m)-score(y,m))>=abs(delta)-1e-12)
  tests.append(dict(compare=M[i]+' - '+M[j],metric=m,delta_pp=100*delta,low95_pp=100*lo,high95_pp=100*hi,p_exact=p))
wins=X[:,:,:,:,3].sum(2).reshape(4,40)
assert np.array_equal(wins.T, np.array([[int(x[v]) for v in M] for x in read(d/'cases.csv')]))
b,f=wins[[0,3]]>=3
n=int(sum(f&~b));l=int(sum(b&~f))
mp=binomtest(n,l+n).pvalue if n+l else 1
print('McNemar',n,l,mp)
for t in tests:
 if t['metric']=='f1' or t['compare']=='full - baseline':print(t)
print([z for z in stats if z['metric'] in ('f1','support')])
print('weak',[(ids[i],v) for i,v in enumerate(wins[3]) if v<5])

for name,values in [('intervals.csv',stats),('tests.csv',tests)]:
 expected=read(d/name)
 assert len(values)==len(expected)
 for x,y in zip(values,expected):
  for k,v in x.items():
   if isinstance(v,str): assert y[k]==v
   else: assert math.isclose(float(v),float(y[k]),abs_tol=1e-8)
print('PASS 800 paired records, intervals and tests')

