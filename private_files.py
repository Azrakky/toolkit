"""Opt-in private file library. No generated output is retained automatically."""
import base64,io,re,uuid
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,quote
from cloud_storage import cloud,mongo,utc,put_object,get_object,delete_object
from PIL import Image
MIMES={'.pdf':'application/pdf','.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','.xls':'application/vnd.ms-excel','.doc':'application/msword','.csv':'text/csv','.txt':'text/plain','.zip':'application/zip','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.gif':'image/gif','.mp4':'video/mp4'}
MAX=20*1024*1024
def safe_name(name):return Path(str(name).replace('\\','/')).name[:150]
def add(role,name,data,category='documents',label=''):
    if category not in ('documents','logos'):raise PermissionError()
    name=safe_name(name);ext=Path(name).suffix.lower()
    if ext not in MIMES or not 0<len(data)<=MAX:raise ValueError('Choose a supported file up to 20 MB.')
    mime=MIMES[ext]
    if category=='logos':
        if not mime.startswith('image/') or len(data)>1500000 or not 1<=len(label)<=80:raise ValueError('Choose a named image under 1.5 MB.')
        with Image.open(io.BytesIO(data)) as im:
            if im.width*im.height>25_000_000:raise ValueError('Image exceeds pixel limit.')
            if im.format!={'image/png':'PNG','image/jpeg':'JPEG','image/gif':'GIF','image/webp':'WEBP'}[mime]:raise ValueError('File extension does not match image.')
            im.verify()
    ident=uuid.uuid4().hex;key=f'toolkit/files/{category}/{ident}'
    digest=put_object(key,data,mime)
    row={'_id':ident,'role':role,'category':category,'key':key,'name':name,'label':label,'mime':mime,'size':len(data),'sha256':digest,'created':utc()}
    mongo().private_files.insert_one(row)
    return public(row)
def public(row):
    return {'id':row['_id'],'name':row['name'],'label':row.get('label',''),'mime':row['mime'],'size':row['size'],'created':row['created'].isoformat()}
def records(role,category):
    if category not in ('documents','logos'):raise PermissionError()
    return [public(r) for r in mongo().private_files.find({'role':role,'category':category}).sort('created',-1).limit(1000)]
def lookup(role,id):
    row=mongo().private_files.find_one({'_id':id,'role':role})
    if not row:raise ValueError('File not found.')
    return row
def handle(h,method):
    if not cloud():return h.respond(409,{'error':'Private cloud files require cloud mode.'})
    route=urlsplit(h.path);action=route.path.rsplit('/',1)[-1];q=parse_qs(route.query);role=h.role
    try:
        if method=='GET' and action=='list':return h.respond(200,{'files':records(role,q.get('category',['documents'])[0])})
        if method=='GET' and action=='download':
            row=lookup(role,q.get('id',[''])[0]);raw=get_object(row['key'],row['sha256'])
            h.send_response(200);h.send_header('Content-Type',row['mime']);h.send_header('Content-Length',str(len(raw)))
            disposition='inline' if row['category']=='logos' and row['mime'].startswith('image/') and q.get('inline',[''])[0]=='1' else 'attachment'
            h.send_header('Content-Disposition',disposition+"; filename*=UTF-8''"+quote(row['name'],safe=''));h.end_headers();h.wfile.write(raw);return
        if method=='POST':
            from access import read
            d=read(h,28*1024*1024)
            if action=='upload':
                raw=base64.b64decode(d.get('data',''),validate=True)
                return h.respond(201,add(role,d.get('name',''),raw,d.get('category','documents'),str(d.get('label',''))))
            if action=='delete':
                row=lookup(role,d.get('id',''))
                # Remove reference first. Failed object deletion is reported for offline audit.
                if mongo().private_files.delete_one({'_id':row['_id'],'role':role}).deleted_count:
                    try:delete_object(row['key'])
                    except Exception:return h.respond(200,{'ok':True,'warning':'File hidden; storage cleanup pending administrator audit.'})
                return h.respond(200,{'ok':True})
        return h.respond(404,{'error':'Unknown file action.'})
    except PermissionError:return h.respond(403,{'error':'Administrator access required.'})
    except (ValueError,TypeError,KeyError,OSError):return h.respond(400,{'error':'Invalid file or request.'})
    except Exception:return h.respond(503,{'error':'Private cloud file operation unavailable.'})
