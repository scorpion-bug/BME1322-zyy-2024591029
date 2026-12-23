from pathlib import Path
import tempfile,subprocess,json,csv,re,io,html
d=Path.cwd()
m=list(csv.DictReader(open('管理员映射_勿发评审.csv',encoding='utf-8-sig')))
assert len(m)==306
for role in 'AB':
 s=Path('评审'+role+'.html').read_text(encoding='utf8')
 items=json.loads(s.split('const rows=')[1].split(",role='")[0])
 assert len(items)==153 and {r['id'] for r in items}=={x['盲号'] for x in m if x['评审']==role}
 with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
  f=Path(tmp)/'check.html'
  f.write_text(s.replace('</body>','').replace('</html>','')+"""
<script>
try{
if(rows.length!==153||!$('quotes').children.length)throw Error('render');
buttons[0].click();$('note').value='备注,测试';$('note').oninput();$('nextOpen').click();
buttons[1].click();$('next').click();buttons[2].click();
const saved=JSON.parse(localStorage.getItem(key));
if(!valid(saved)||valid({...saved,role:'X'})||saved.marks[0].note!=='备注,测试'||saved.marks[2].v!=='?')throw Error('backup');
$('clear').click();if(marks[2].v!=='')throw Error('undo');
$('filter').value='0';$('filter').onchange();if(pos!==1)throw Error('filter');
document.body.textContent='CHECK_OK'+JSON.stringify(csv())
}catch(e){document.body.textContent='FAIL '+e.message}
</script></html>""",encoding='utf8')
  cmd=[r'C:\Program Files\Google\Chrome\Application\chrome.exe','--headless','--disable-background-networking','--disable-gpu','--no-first-run','--user-data-dir='+tmp+'/profile','--dump-dom',f.as_uri()]
  p=subprocess.run(cmd,capture_output=True,timeout=35)
  text=p.stdout.decode('utf8')
  if 'CHECK_OK' not in text:raise Exception(text[-160:]+p.stderr.decode('utf8','replace')[-250:])
  data=json.loads(html.unescape(text.split('CHECK_OK')[-1].split('</body>')[0].strip()))
  result=list(csv.DictReader(io.StringIO(data.lstrip(chr(65279)))))
  assert len(result)==153 and result[0]['理由']=='备注,测试' and result[1]['评分']=='0' and result[2]['评分']==''
  print(role,'PASS',len(result))
