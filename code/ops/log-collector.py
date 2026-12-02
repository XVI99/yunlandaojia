"""Ship bounded, sanitized application log batches with persistent byte cursors and idempotent IDs."""
import datetime as dt,hashlib,json,os,re,time
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parents[1];R=ROOT/'.runtime';C=json.loads((R/'runtime.json').read_text());ES='http://'+C['INFRA_HOST']+':9200';CURSOR=R/'logs.cursor.json'
try:state=json.loads(CURSOR.read_text())
except (FileNotFoundError,ValueError):state={}
secrets=[str(value) for key,value in C.items() if any(word in key for word in ['PASSWORD','TOKEN','KEY']) and len(str(value))>8]
while True:
 try:
  response=requests.put(ES+'/yunlan_runtime_logs',json={'mappings':{'properties':{'@timestamp':{'type':'date'},'order_id':{'type':'keyword'},'trace_id':{'type':'keyword'},'service':{'type':'keyword'},'message':{'type':'text'}}}},timeout=5)
  if response.status_code not in [200,400]:response.raise_for_status()
  for name in ['fulfillment.stdout.log','fulfillment.stderr.log']:
   path=R/name
   if not path.exists():continue
   with path.open('rb') as stream:
    head=hashlib.sha256(stream.read(4096)).hexdigest();old=state.get(name,{})
    position=old.get('position',0) if old.get('head')==head else 0
    if position>path.stat().st_size:position=0
    stream.seek(position);chunk=stream.read(262144)
   end=chunk.rfind(b'\n')+1
   if not end:continue
   lines=[];cursor=position
   for raw in chunk[:end].splitlines(keepends=True):
    text=raw.decode('utf-8','replace').strip();cursor+=len(raw)
    if not any(word in text for word in ['order=',' ERROR ',' WARN ']):continue
    for secret in secrets:text=text.replace(secret,'[redacted]')
    text=re.sub(r'(?i)(authorization\s*[:=]\s*)(\S+)',r'\1[redacted]',text)
    match=re.search(r'order=([a-zA-Z0-9-]+)',text);trace=re.search(r'trace[=_]([0-9a-f]{32})',text)
    doc={'@timestamp':dt.datetime.now(dt.timezone.utc).isoformat(),'service':'yunlan-fulfillment','message':text[:4000],'order_id':match.group(1) if match else '', 'trace_id':trace.group(1) if trace else ''}
    id=hashlib.sha256((name+str(cursor)+text).encode()).hexdigest();lines += [json.dumps({'index':{'_index':'yunlan_runtime_logs','_id':id}}),json.dumps(doc,ensure_ascii=False)]
   if lines:
    result=requests.post(ES+'/_bulk',data=('\n'.join(lines)+'\n').encode(),headers={'Content-Type':'application/x-ndjson'},timeout=10);result.raise_for_status()
    if result.json().get('errors'):raise RuntimeError('log bulk contains failed items')
   state[name]={'head':head,'position':position+end}
   temp=CURSOR.with_suffix('.tmp');temp.write_text(json.dumps(state));os.replace(temp,CURSOR)
 except Exception as e:print('Log collection retry:',type(e).__name__,flush=True)
 time.sleep(1)
