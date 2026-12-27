const fs=require('fs'),vm=require('vm'),path=require('path'),crypto=require('crypto');
const root=process.argv[2],out=process.argv[3],live=process.argv[4]==='live',model=process.argv[5];
const load=n=>fs.readFileSync(path.join(root,'chrome/content/zotero',n+'.js'),'utf8');
const js=load('paperLibrary'), coach=load('paperCoach');
const env={URL,PaperNotice:Error};
vm.runInNewContext(js.slice(js.indexOf('const stop = new Set',js.indexOf('/* Paper study workspace */')),js.indexOf('function connection()')),env);
vm.runInNewContext(coach,env);
const variant=process.argv[6],budget=Number(process.argv[7]);
const ledger=path.join(path.dirname(out),'usage.jsonl');
const readRows=f=>fs.existsSync(f)?fs.readFileSync(f,'utf8').split('\n').filter(Boolean).map(l=>JSON.parse(l)):[];
// Reserve conservative maximum cost before sending, keep reservation after an interrupted request.
const debits=new Map(readRows(ledger).map(x=>[x.id,x.cny]));
function record(id,cny) {
 fs.appendFileSync(ledger,JSON.stringify({id,cny})+'\n');
 debits.set(id,cny);
}
function reserve(body,limit) {
 const t=new Date(Date.now()+8*3600000),h=t.getUTCHours();
 const peak=t.getUTCDay()%6!==0&&((h>=8&&h<12)||(h>=13&&h<18));
 const rate=peak?2:1;
 const cap=rate*(Buffer.byteLength(body)+512+4*limit)/1e6;
 if(!(budget>0)||[...debits.values()].reduce((a,b)=>a+b,0)+cap>budget)throw Error('BUDGET');
 const id=crypto.randomUUID();record(id,cap);
 return usage=>{
  if(!usage)return;
  const cost=rate*((usage.prompt_cache_hit_tokens||0)*.02+(usage.prompt_cache_miss_tokens??usage.prompt_tokens)+4*usage.completion_tokens)/1e6;
  if(Number.isFinite(cost)&&cost>=0) record(id,cost);
 };
}
const file=path.join(out,'predictions.jsonl');
const completed=new Map(readRows(file).map(r=>[r.key,r]));
async function main(){
for(const {text,questions,pid,dense} of JSON.parse(fs.readFileSync(0,'utf8'))){
 const paper=Object.assign(env.indexPaper(text),{edges:[]});
 if(!paper.rows.length)throw Error('EMPTY_PDF');
 const view=({page,quote})=>({page,quote});
 const ranked=questions.map(({case_id,question,claim})=>{
   const {hits}=env.PaperCoach.search(paper,question,claim,env.retrieve,'',4);
   const rows=ids=>ids.slice(0,4).map(i=>view(paper.rows[i-1]));
   return {case_id,original:env.retrieve(paper,question+' '+claim,4).map(view),coach:rows(hits),dense:rows(dense[case_id])};
 });
 fs.writeFileSync(path.join(out,pid+'.retrieval.json'),JSON.stringify(ranked));
 for(const task of [{case_id:pid,method:'terms'},...questions.flatMap(q=>['baseline','agent'].map(method=>({...q,method})))]){
  const {case_id,method,question,claim}=task,key=case_id+'_'+method;
  if(completed.has(key)){
   const prior=completed.get(key);
   if(method==='terms')Object.assign(paper,{concepts:prior.concepts||[],edges:prior.edges||[]});
   continue;
  }
  const r={key,case_id,method,model,live,calls:0,tokens:0,usageComplete:true,requests:[]},start=Date.now();
  async function call(messages){
   r.calls++;
   const user=JSON.parse(messages[1].content);
   if(!live){
    if(Array.isArray(user)){
     const terms=user.flatMap(({text,id})=>(text.match(/\b[a-zA-Z]{5,}\b/g)||[]).map(term=>({term,id})));
     return JSON.stringify({terms,edges:[]});
    }
    if(user.terms)return JSON.stringify({edges:[]});
    if(!user.passages)return 'patient model method study';
    return JSON.stringify({student:user.claim,label:'正确',reason:'模拟输出，不得评分',checks:[{point:'测试',state:'符合',ids:[user.passages[0].id]}],ids:[user.passages[0].id]});
   }
   const limit=method==='agent'?1024:2048;
   const body=JSON.stringify({model,messages,thinking:{type:'disabled'},temperature:0,max_tokens:limit,stream:false});
   const log={sha256:crypto.createHash('sha256').update(body).digest('hex')};r.requests.push(log);
   const settle=reserve(body,limit);
   const res=await fetch('https://api.deepseek.com/chat/completions',{method:'POST',redirect:'error',headers:{Authorization:'Bearer '+process.env.DEEPSEEK_API_KEY,'Content-Type':'application/json'},body,signal:AbortSignal.timeout(180000)});
   if(!res.ok)throw Error('HTTP_'+res.status);
   const data=await res.json();settle(data.usage);log.usage=data.usage;log.model=data.model;log.id=data.id;
   if(data.usage?.total_tokens)r.tokens+=data.usage.total_tokens;else r.usageComplete=false;
   const content=data.choices?.[0]?.message?.content;
   if(!content)throw Error('EMPTY_RESPONSE');
   return content;
  }
  env.complete=call;
  try{
   if(method==='terms'){
    const graph=await env.PaperCoach.knowledge(paper,call);
    Object.assign(paper,graph);Object.assign(r,graph);
    r.terms=graph.concepts.map(t=>t.term);
   }else r.result=await env.PaperCoach.run({paper,question,claim,variant,semantic:async()=>({ranks:[dense[case_id]],cached:true}),retrieve:env.retrieve,call,baseline:method==='baseline'});
   if(!live&&method!=='terms'&&!r.result.evidence?.length)throw Error('mock failed');
  }catch(e){
   if(e.message==='BUDGET')throw Error('Budget reached before '+key);
   if(!live)throw e;
   if(method==='terms'){paper.concepts=[];paper.edges=[];}
   if(!['INVALID_REFERENCE','Invalid graph'].includes(e.message)&&e.name!=='SyntaxError')throw Error(key+' '+(/^HTTP_\d+$/.test(e.message)?e.message:e.name)+' stopped; resume same run');
   r.error='INVALID_OUTPUT'
  }
  r.seconds=(Date.now()-start)/1000;
  fs.appendFileSync(file,JSON.stringify(r)+'\n');console.log(key,r.error||'OK');
 }
}
}
main().catch(e=>{console.error(e.message);process.exitCode=1})

