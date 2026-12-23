"""Private one-shot bridge. No HTTP server. Run with Python -I -S."""
import html, ipaddress, json, re, socket, sys
from pathlib import Path
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode, quote, urlsplit
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
class Notice(Exception): pass

def get_json(url):
    with urlopen(Request(url, headers={'Accept':'application/json'}), timeout=15) as r:
        return json.loads(r.read(2_000_000))

def public(url):
    loc = urlsplit(url)
    if loc.scheme != 'https' or not loc.hostname or loc.username or loc.password or loc.port not in (None,443):
        raise ValueError()
    ips = socket.getaddrinfo(loc.hostname,443,type=socket.SOCK_STREAM)
    if not ips or any(not ipaddress.ip_address(a[4][0]).is_global for a in ips):
        raise ValueError()

class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def download(url):
    public(url)
    with build_opener(Redirect()).open(Request(url,headers={'Accept':'application/pdf'}),timeout=15) as resp:
        data = resp.read(64*1024*1024+1)
    if len(data)>64*1024*1024 or b'%PDF-' not in data[:1024]:
        raise ValueError()
    return data

def fetch(doi,email,folder):
    doi = re.sub(r'^https?://(?:dx\.)?doi\.org/|^doi:\s*','',doi.strip(),flags=re.I)
    if not re.fullmatch(r'10\.\d{4,9}/[^\s]{1,230}',doi):
        raise Notice('请输入有效的 DOI 或 doi.org 链接。')
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email):
        raise Notice('Unpaywall 需要有效的联系邮箱。')
    try:
        hit=get_json('https://api.unpaywall.org/v2/'+quote(doi,safe='/')+'?'+urlencode({'email':email}))
    except HTTPError as e:
        raise Notice({404:'未找到此 DOI，请检查编号。',422:'Unpaywall 未接受此邮箱或 DOI。',429:'Unpaywall 请求过多，请稍后重试。'}.get(e.code,'Unpaywall 查询失败，请检查网络或邮箱。'))
    locs=[hit.get('best_oa_location') or {},*(hit.get('oa_locations') or [])]
    urls=list(dict.fromkeys(loc['url_for_pdf'] for loc in locs if loc and loc.get('url_for_pdf')))
    if not urls:
        raise Notice('Unpaywall 未提供开放 PDF 直链。可从出版商获取授权全文后使用「导入文件」。')
    import pymupdf
    for url in urls[:4]:
        try:
            data=download(url)
            with pymupdf.open(stream=data,filetype='pdf') as doc:
                if not doc.is_pdf or doc.needs_pass or not doc.page_count: continue
        except (OSError, ValueError,RuntimeError): continue
        (folder/'paper.pdf').write_bytes(data)
        return dict(doi=doi,title=hit.get('title') or doi,url=url,year=hit.get('year'),journal=hit.get('journal_name'))
    raise Notice('找到开放记录，但无法获取有效 PDF（站点限制、加密或超过 64 MB）。请手动导入。')

def extract(path):
    import pymupdf
    with pymupdf.open(path) as doc:
        if doc.needs_pass: raise Notice('PDF 已加密，请先解锁。')
        pages=[]
        size=0
        for page in doc:
            text=page.get_text('text',sort=True).replace('\f',' ').replace('\0','')
            size+=len(text)
            if size>8_000_000: raise Notice('论文过长，请分卷后导入。')
            pages.append(text)
        return {'text':'\f'.join(pages),'pages':len(pages)}

def chunks(text):
    while len(text.encode())>500:
        s=text.encode()[:500].decode(errors='ignore')
        cut=max((m.end() for m in re.finditer(r'[。！？]|\s+',s)),default=0)
        if cut<len(s)//2: cut=len(s)
        yield text[:cut]
        text=text[cut:]
    if text: yield text

def translate(text,target):
    pair='en|zh-CN' if target=='zh' else 'zh-CN|en'
    parts=[]
    for chunk in chunks(text.strip()):
        if not chunk.strip(): continue
        response=get_json('https://api.mymemory.translated.net/get?'+urlencode({'langpair':pair,'q':chunk.strip()}))
        if response.get('quotaFinished') or str(response.get('responseStatus'))=='429':
            raise Notice('MyMemory 免费额度已用完，请稍后再试或切换服务。')
        if str(response.get('responseStatus'))!='200':
            raise Notice('MyMemory 未接受请求，请缩短选段并检查翻译方向。')
        result=(response.get('responseData') or {}).get('translatedText')
        if not result: raise Notice('MyMemory 没有返回译文。')
        parts.append(html.unescape(result).strip())
    return {'translation':(' ' if target=='en' else '').join(parts)}

def main(folder):
    action=None
    try:
        job=json.loads((folder/'input.json').read_text(encoding='utf-8-sig'))
        action=job['action']
        if action=='extract': result=extract(job['path'])
        elif action=='semantic':
            try:
                sys.path.insert(0,str(Path(sys.executable).resolve().parent.parent/'semantic'))
                from local_e5 import handle
                result=handle(job,folder.parent)
            except Exception as error:
                raise Notice('本地语义检索不可用，已切换关键词检索。') from error
        elif action=='doi': result=fetch(job['doi'],job['email'],folder)
        elif action=='translate': result=translate(job['source'],job['target'])
        else: raise Notice('未知操作。')
    except Notice as e: result={'error':str(e)}
    except ImportError: result={'error':'未加载 PyMuPDF，请检查 paper-tools/runtime。'}
    except HTTPError as e: result={'error':f'远程服务返回 HTTP {e.code}，请稍后重试。'}
    except Exception:
        result={'error':'无法解析 PDF，请确认文件完整且已下载。' if action=='extract' else '远程服务无法连接或响应异常，请检查网络后重试。'}
    (folder/'output.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')

if __name__=='__main__': main(Path(sys.argv[1]))
