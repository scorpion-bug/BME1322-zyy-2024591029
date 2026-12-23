from pathlib import Path
import os,sys,csv,re,json,unicodedata as u,collections
home=Path(__file__).resolve().parent
app=home.parent
archive=app/'人工审核记录与修订参考标签'
data=archive/'05_当前参考标签'
pdf=app/'课程论文'
os.chdir(home)
os.environ['PATH']=str(home)+os.pathsep+os.environ['PATH']
sys.path.insert(0,str(app/'app/staging/PaperLibrary_win-x64/paper-tools/runtime'))
import pymupdf
def csvread(p):
 with open(p,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(p,rows):
 with open(p,'w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def norm(t):return ''.join(c for c in u.normalize('NFKC',t).casefold() if c.isalnum())
