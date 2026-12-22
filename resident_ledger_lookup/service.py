import os,json,re,hashlib,hmac,base64,io,tempfile,threading,time
from pathlib import Path
from datetime import datetime,timezone
from urllib.parse import urlparse,parse_qs
from openpyxl import load_workbook
from cloud_storage import cloud
LOCK=threading.RLock()
CACHE=None
ATTEMPTS=[]
def path():
    return Path(os.environ.get('LEDGER_DATA_DIR', '/data' if os.environ.get('RAILWAY_ENVIRONMENT') else str(Path(__file__).resolve().parents[1]/'private_data')))/'resident_ledgers.json'
def norm(v): return re.sub(r'[\s-]+','',str(v or '').casefold())
def convert(source):
    w=load_workbook(source,read_only=True,data_only=True); records=[]; invalid=[]
    try:
        for s in w:
            rows=[list(r[:8])+[None]*max(0,8-len(r)) for r in s.values if any(x not in (None,'') for x in r)]
            header=next((i for i,r in enumerate(rows) if str(r[1]).strip()=='Date' and str(r[2]).strip()=='Description'),None)
            if header is None: invalid.append(s.title); continue
            meta={str(r[6]).strip().rstrip(':'):r[7] for r in rows[:header] if r[6] not in ('',None)}
            names=[str(r[2]).strip() for r in rows[:header] if r[2] not in ('',None)]
            unit=str(meta.get('Unit') or '').strip(); name=names[0] if names else ''
            if not unit or not name: invalid.append(s.title); continue
            aging={}; tx=[]
            for i,r in enumerate(rows[header+1:],header+1):
                if str(r[2]).strip()=='Current' and str(r[3]).strip()=='30 Days':
                    if i+1<len(rows): aging=dict(zip(r[2:7],rows[i+1][2:7]))
                    break
                tx.append([r[j] for j in (1,2,5,6,7)])
            records.append(dict(id=hashlib.sha256(s.title.encode()).hexdigest()[:24],sheet=s.title,name=name,unit=unit,code=str(meta.get('Resident Code') or '').strip(),address=' '.join(names[1:]),meta={k:v for k,v in meta.items() if not k.startswith('Tel Num')},transactions=tx,aging=aging))
    finally: w.close()
    duplicates=len(records)-len({(norm(r['unit']),norm(r['code'])) for r in records})
    return dict(updated=datetime.now(timezone.utc).isoformat(),records=records,invalid=invalid,duplicates=duplicates)
def install(data):
    if cloud():
        from ledger_cloud import install
        return install(data)
    global CACHE
    if not data['records'] or data['invalid'] or data['duplicates']: raise ValueError('Import validation failed; existing database unchanged.')
    p=path();p.parent.mkdir(parents=True,exist_ok=True)
    with LOCK:
        fd,tmp=tempfile.mkstemp(dir=p.parent); 
        try:
            with os.fdopen(fd,'w',encoding='utf8') as f: json.dump(data,f,default=str,ensure_ascii=False)
            os.replace(tmp,p); CACHE=data
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
def load():
    if cloud():
        from ledger_cloud import load
        return load()
    global CACHE
    with LOCK:
        if CACHE is None: CACHE=json.loads(path().read_text(encoding='utf8'))
        return CACHE
def auth(h):
    if getattr(h,'role',None) in ('admin','assistant'): return True
    h.respond(401,{'error':'Sign in first.'});return False
def handle(h,method):
    if not auth(h):return
    route=urlparse(h.path).path
    try:
        if method=='POST' and route=='/api/ledgers/update':
            n=int(h.headers.get('Content-Length','0'))
            if not 0<n<=20*1024*1024:return h.respond(400,{'error':'Invalid workbook size.'})
            data=convert(io.BytesIO(h.rfile.read(n))); stats={k:data[k] for k in ('updated','invalid','duplicates')};stats['count']=len(data['records'])
            if data['invalid'] or data['duplicates'] or not data['records']:return h.respond(422,{'error':'Validation failed; database unchanged.',**stats})
            install(data);return h.respond(200,stats)
        if method!='GET':return h.respond(405,{'error':'Unsupported method'})
        data=load(); records=data['records']
        if route=='/api/ledgers/stats':return h.respond(200,{'count':len(records),'updated':data['updated']})
        if route=='/api/ledgers/search':
            q=norm(parse_qs(urlparse(h.path).query).get('q',[''])[0]); matches=[{k:r[k] for k in ('id','name','unit','code','sheet')} for r in records if q and any(q in norm(r[k]) for k in ('name','unit','code','address','sheet'))];return h.respond(200,{'results':matches})
        r=next((r for r in records if r['id']==route.rsplit('/',1)[-1]),None);return h.respond(200,r) if r else h.respond(404,{'error':'Ledger not found'})
    except FileNotFoundError:return h.respond(404,{'error':'Archive not loaded. Use Update Ledger Database once.'})
    except Exception:return h.respond(400,{'error':'Unable to process ledger request. Existing archive retained.'})
