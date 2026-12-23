"""Encode blind questions and PDF sentences using the same bridge as the desktop."""
from audit import app,data,Path,sys,write
sys.path.insert(0,str(app/'paper-tools'))
sys.path.insert(0,str(app/'semantic'))
from paper import extract
from local_e5 import Encoder
from time import perf_counter
import subprocess,json,hashlib

NODE = """
const fs=require('fs'),vm=require('vm'),env={URL,PaperNotice:Error};
const js=fs.readFileSync('chrome/content/zotero/paperLibrary.js','utf8');
vm.runInNewContext(js.slice(js.indexOf('const stop = new Set',js.indexOf('/* Paper study workspace */')),js.indexOf('function connection()')),env);
process.stdout.write(JSON.stringify(env.indexPaper(fs.readFileSync(0,'utf8')).rows.map(x=>x.quote)));
"""
def sentences(text):
    return json.loads(subprocess.run([str(app/'experiments/node.exe'),'-e',NODE],cwd=app,input=text.encode(),stdout=subprocess.PIPE,check=True).stdout)

