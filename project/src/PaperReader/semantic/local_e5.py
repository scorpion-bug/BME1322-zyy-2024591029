"""Local-only multilingual sentence retrieval. No service, network or user text logs."""
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'packages'))
os.environ['TOKENIZERS_PARALLELISM'] = 'false'
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

WEIGHTS = 'f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193'
VOCAB = '0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39'
SCHEMA = 'e5-v1-passages-192-f32-mean-' + WEIGHTS + VOCAB
LIMIT = 5000

def check_file(path, expected):
    with path.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest() != expected:
            raise ValueError('E5 file integrity check failed')

def eligible_text(text):
    s = re.sub(r'https?://\S+|\b(?:doi|pmid)\s*:\s*\S+', '', text, flags=re.I)
    if re.match(r'^\s*\d+\.\s+.*\bet al\.',s,re.I):
        return False
    return len(re.findall(r'[a-zA-Z]{2,}',s))>=4 or len(re.findall(r'[\u3400-\u9fff]',s))>=5

class Encoder:
    def __init__(self):
        model = ROOT / 'model_quantized.onnx'
        vocab = ROOT / 'tokenizer.json'
        check_file(model, WEIGHTS)
        check_file(vocab, VOCAB)
        self.tokenizer = Tokenizer.from_file(str(vocab))
        self.tokenizer.enable_truncation(max_length=192)
        self.tokenizer.no_padding()
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = min(4,os.cpu_count() or 1)
        opt.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model), sess_options=opt, providers=['CPUExecutionProvider'])

    def encode(self, texts, prefix):
        tokens = self.tokenizer.encode_batch([prefix + s for s in texts])
        order = sorted(range(len(tokens)), key=lambda i:len(tokens[i].ids))
        result = np.empty((len(tokens),384), dtype=np.float32)
        for offset in range(0,len(order),16):
            batch = order[offset:offset+16]
            ids = np.full((len(batch),len(tokens[batch[-1]].ids)),1,dtype=np.int64)
            mask = np.zeros_like(ids)
            for row,i in enumerate(batch):
                values = tokens[i].ids
                ids[row,:len(values)] = values
                mask[row,:len(values)] = 1
            hidden, = self.session.run(['last_hidden_state'], {
                'input_ids':ids, 'attention_mask':mask, 'token_type_ids':np.zeros_like(ids)})
            hidden *= mask[:,:,None].astype(np.float32)
            vec = hidden.sum(axis=1) / mask.sum(axis=1,keepdims=True).astype(np.float32)
            result[batch] = vec / np.maximum(np.linalg.norm(vec,axis=1,keepdims=True),1e-9)
        if not np.isfinite(result).all():
            raise ValueError('Invalid embeddings')
        return result

    def index(self, rows, cache):
        key = hashlib.sha256((SCHEMA+json.dumps(rows,ensure_ascii=False,separators=(',',':'))).encode()).hexdigest()
        path = Path(cache) / (key+'.bin')
        size = len(rows)*384*4
        try:
            if path.stat().st_size == size+32:
                raw = path.read_bytes()
                if hashlib.sha256(raw[32:]).digest()==raw[:32]:
                    vectors = np.frombuffer(raw, dtype='<f4', offset=32).reshape(len(rows),384)
                    if np.isfinite(vectors).all():
                        return vectors, True
        except OSError:
            pass
        vectors = self.encode(rows,'passage: ')
        tmp = None
        try:
            path.parent.mkdir(exist_ok=True,parents=True)
            raw = vectors.astype('<f4',copy=False).tobytes()
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                tmp = Path(f.name)
                f.write(hashlib.sha256(raw).digest())
                f.write(raw)
            os.replace(tmp,path)
        except OSError:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        return vectors,False

    def rank(self, rows, questions, cache):
        if not 1<=len(rows)<=LIMIT or any(not isinstance(r,str) or not 0<len(r)<=600 for r in rows):
            raise ValueError('Invalid sentence list')
        if not 1<=len(questions)<=40:
            raise ValueError('Invalid query count')
        start=perf_counter()
        vectors, cached = self.index(rows,cache)
        ready=perf_counter()
        # Downweight repeated language and layout bias specific to this document.
        center = vectors.mean(axis=0)
        base = vectors - center
        base /= np.maximum(np.linalg.norm(base,axis=1,keepdims=True),1e-8)
        eligible = np.array([eligible_text(t) for t in rows])
        if not eligible.any(): return dict(ranks=[[] for _ in questions],cached=cached,model='multilingual-e5-small-int8',
                                           index_ms=round((ready-start)*1000),query_ms=0)
        results=[]
        for q in questions:
            question,claim = (q.get(k,'').strip() for k in ('question','claim'))
            if not question and not claim:raise ValueError('Empty query')
            queries=[question or claim]
            if question and claim:queries.append(question+' '+claim)
            q = self.encode(queries,'query: ') - center
            q /= np.maximum(np.linalg.norm(q,axis=1,keepdims=True),1e-8)
            scores = q @ base.T
            fused = 0.45*scores[0] + 0.55*scores[-1]
            fused[~eligible] = -np.inf
            best = np.argsort(-fused,kind='stable')[:min(24,int(eligible.sum()))]
            results.append([int(i+1) for i in best])
        return dict(ranks=results,cached=cached,model='multilingual-e5-small-int8',
                    index_ms=round((ready-start)*1000),query_ms=round((perf_counter()-ready)*1000))

def handle(job, profile):
    return Encoder().rank(job['rows'],[{'question':job['question'],'claim':job['claim']}],
                          Path(profile)/'paper-e5-cache')
