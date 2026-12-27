"""Offline launcher and updater for the Windows handoff copy."""
import sys, os, shutil, subprocess, zipfile, tempfile
from pathlib import Path
root=Path(__file__).resolve().parent
app=root/'app/staging/PaperLibrary_win-x64'
src=root/'paper-tools'
tools=app/'paper-tools'
bundle=app/'app/omni.ja'
prefix='chrome/content/zotero/'
pending=root/'pending/omni.ja'
sys.path[:0]=[str(src),str(tools/'runtime')]

def assets():
    return {prefix+name:(root/prefix/name).read_bytes() for name in
            ['paperLibrary.js','paperLibrary.css','paperCoach.js','zoteroPane.xhtml']}

def check(package,changes):
    with zipfile.ZipFile(package) as archive:
        for key,data in changes.items():
            if archive.read(key)!=data: raise ValueError('Not updated: '+key)
        if len(archive.namelist())!=len(set(archive.namelist())): raise ValueError('Duplicate bundled assets')
        broken=archive.testzip()
        if broken: raise ValueError(broken)

def tests():
    import paper,pymupdf
    if not (app/'zotero.exe').is_file(): raise FileNotFoundError('zotero.exe')
    node=root/'experiments/node.exe'
    if node.exists():
        for name in ('paperLibrary.js','paperCoach.js'):
            subprocess.run([str(node),'--check',str(root/prefix/name)],check=True)
    print('Python',sys.version.split()[0],'PyMuPDF',pymupdf.VersionBind)

def in_use():
    lock=root/'library-profile/parent.lock'
    try:
        with lock.open('rb'): return False
    except FileNotFoundError: return False
    except PermissionError: return True

def stage():
    tests()
    changes=assets()
    pending.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=pending.parent) as tmp:
        out=Path(tmp)/'omni.ja'
        with zipfile.ZipFile(bundle) as old,zipfile.ZipFile(out,'w') as new:
            for entry in old.infolist():
                key=entry.filename
                if key in changes:
                    new.writestr(entry,changes.pop(key))
                else:
                    new.writestr(entry,old.read(entry))
            for key,data in changes.items():
                new.writestr(key,data,compress_type=zipfile.ZIP_DEFLATED)
        check(out,assets())
        os.replace(out,pending)
    print('Staged. Exit PaperReader and run Start.cmd to activate.')

def activate():
    if in_use(): raise RuntimeError('Please exit PaperReader first, then run Start.cmd again.')
    check(pending,assets())
    backup=root/'previous'
    backup.mkdir(exist_ok=True)
    shutil.copy2(bundle,backup/'omni.ja')
    shutil.copy2(tools/'paper.py',backup/'paper.py')
    os.replace(pending,bundle)
    try:
        shutil.copy2(src/'paper.py',tools/'paper.py')
        check(bundle,assets())
    except Exception:
        os.replace(bundle,pending)
        shutil.copy2(backup/'omni.ja',bundle)
        shutil.copy2(backup/'paper.py',tools/'paper.py')
        raise
    print('Activated. Backup: previous/')

def update():
    stage()
    if not in_use(): activate()

def launch():
    if pending.exists(): activate()
    profile=root/'library-profile'
    profile.mkdir(exist_ok=True)
    prefs=profile/'user.js'
    if not prefs.exists():
        prefs.write_text(''.join(f'user_pref("{k}", {v});\n' for k,v in {
            'extensions.zotero.firstRun2':'false','extensions.zotero.sync.autoSync':'false',
            'extensions.zotero.sync.reminder.setUp.enabled':'false',
            'extensions.zotero.sync.reminder.autoSync.enabled':'false',
            'extensions.zoteroWinWordIntegration.skipInstallation':'true',
            'extensions.zoteroOpenOfficeIntegration.skipInstallation':'true',
            'app.update.auto':'false'}.items()),encoding='utf8')
    env=dict(os.environ,PR_COURSE=str(root/'课程论文'),PAPER_PYTHON=str(root/'python/pythonw.exe'))
    for name in ("LLM_BASE_URL","LLM_MODEL","LLM_API_KEY","DEEPSEEK_API_KEY"):
        env.pop(name,None)
    proc=subprocess.Popen([str(app/'zotero.exe'),'-no-remote','-profile',str(profile),'-datadir','profile',
                      '-skip-feed-updates','-purgecaches'],cwd=app,env=env)
    import time
    for _ in range(120):
        if (profile/'parent.lock').exists():break
        time.sleep(.5)
    sys.path.insert(0,str(root))
    from window_icons import watch
    watch(app/'zotero.exe',root/'PaperReader.ico')
    proc.wait()
    while True:
        try:
            with (profile/'parent.lock').open('rb'):break
        except FileNotFoundError:break
        except PermissionError:time.sleep(2)


def verify():
    if pending.exists(): print('Checking pending package, not active until restart.')
    check(pending if pending.exists() else bundle,assets())
    if (src/'paper.py').read_bytes()!=(tools/'paper.py').read_bytes(): raise ValueError('Run Update.cmd')
    tests()
    import pymupdf,json
    with tempfile.TemporaryDirectory(dir=root) as temp:
        folder=Path(temp)
        pdf=folder/'check.pdf'
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72,72),'Sample paper on attention.')
            doc.save(pdf)
        (folder/'input.json').write_text(json.dumps({'action':'extract','path':str(pdf)}))
        subprocess.run([str(root/'python/pythonw.exe'),'-I','-S','-B',str(tools/'paper.py'),temp],check=True,timeout=20)
        if 'attention' not in json.loads((folder/'output.json').read_text(encoding='utf8'))['text']:
            raise ValueError('PDF bridge failed')
        job = dict(action='semantic',question='什么方法用于机器翻译？',claim='',
                   rows=['It was a rainy day in Paris.', 'A neural network was used for machine translation.',
                         'The children visited a museum in March.', 'The music is played on a piano.'])
        for expected in (False,True):
            with tempfile.TemporaryDirectory(dir=folder) as jobdir:
                loc=Path(jobdir)
                (loc/'input.json').write_text(json.dumps(job),encoding='utf8')
                subprocess.run([str(root/'python/pythonw.exe'),'-I','-S','-B',str(tools/'paper.py'),jobdir],check=True,timeout=60)
                out=json.loads((loc/'output.json').read_text(encoding='utf8'))
                if out.get('cached')!=expected or out.get('ranks',[[]])[0][:1]!=[2]:
                    raise ValueError('Local E5 bridge or cache failed')
    print('PASS: desktop, PDF, multilingual E5 and cache.')

if __name__=='__main__':
    {'stage':stage,'start':launch,'update':update,'check':verify}[sys.argv[1]]()


