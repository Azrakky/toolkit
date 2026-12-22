import json, os, base64, re, io
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from . import storage, model, exports, extraction
from .example import EXAMPLE
from PIL import Image
MIMES={'.pdf':'application/pdf','.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.webp':'image/webp','.txt':'text/plain','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','.mp4':'video/mp4'}
def send(h,data,mime,name,inline=False):
    name=re.sub(r'[^a-zA-Z0-9_.-]','_',name)[:150] or 'attachment'
    h.send_response(200);h.send_header('Content-Type',mime);h.send_header('Content-Disposition',('inline' if inline else 'attachment')+'; filename="'+name+'"');h.send_header('Content-Length',str(len(data)));h.end_headers();h.wfile.write(data)
def handle(h,method):
    if getattr(h,'role','') not in ('admin','assistant'):return h.respond(403,{'error':'Sign in first.'})
    path=urlsplit(h.path);route=path.path.removeprefix('/api/serv/');q=parse_qs(path.query)
    try:
        if method=='GET':
            if route=='config':return h.respond(200,{'defaults':model.DEFAULTS,'statuses':model.STATUS,'priorities':model.PRIORITIES,'categories':model.CATEGORIES,'costs':model.COSTS,'ai':bool(os.getenv('OPENAI_API_KEY'))})
            if route=='list':return h.respond(200,{'records':storage.listing()})
            if route=='example':return h.respond(200,model.clean(EXAMPLE))
            if route=='record':return h.respond(200,storage.load(q.get('id',[''])[0]))
            if route=='file':
                name,mime,data=storage.file(q.get('id',[''])[0],q.get('file',[''])[0])
                return send(h,data,mime,name,inline=mime.startswith('image/'))
            if route in ('pdf','docx','zip','email'):
                d=storage.load(q.get('id',[''])[0]);name='SERV_'+re.sub(r'[^A-Za-z0-9_-]+','_',d['title'])[:80]
                if route=='pdf':return send(h,exports.pdf(d),'application/pdf',name+'.pdf')
                if route=='docx':return send(h,exports.docx(d),MIMES['.docx'],name+'.docx')
                if route=='zip':return send(h,exports.package(d),'application/zip',name+'.zip')
                return send(h,(model.subject(d)+'\n\n'+model.email(d)).encode(),'text/plain',name+'.txt')
            return h.respond(404,{'error':'Unknown SERV endpoint.'})
        if method!='POST':return h.respond(405,{'error':'Unsupported method.'})
        length=int(h.headers.get('Content-Length','0'))
        if not 0<length<=18*1024*1024:return h.respond(413,{'error':'Request too large (18 MB maximum).'})
        d=json.loads(h.rfile.read(length));actor=h.role
        if not isinstance(d,dict):raise ValueError('Expected an object.')
        if route=='save':return h.respond(200,storage.save(d,actor))
        if route=='preview':
            v=model.clean(d);return h.respond(200,{'subject':model.subject(v),'email':model.email(v),'followup':model.followup(v),'summary':model.summary(v)})
        if route=='upload':
            name=Path(str(d.get('name','')).replace('\\','/')).name[:150];ext=Path(name).suffix.lower()
            if ext not in MIMES:raise ValueError('Unsupported attachment type.')
            raw=base64.b64decode(d.get('data',''),validate=True)
            if not 0<len(raw)<=12*1024*1024:raise ValueError('Each attachment must be 12 MB or smaller.')
            mime=MIMES[ext]
            if mime.startswith('image/'):
                with Image.open(io.BytesIO(raw)) as im:
                    if im.width*im.height>40_000_000:raise ValueError('Image exceeds pixel limit.')
                    im.verify()
            if ext=='.pdf' and not raw.startswith(b'%PDF'):raise ValueError('Invalid PDF.')
            kind='Photo' if mime.startswith('image/') else 'Video' if ext=='.mp4' else 'Document'
            return h.respond(200,storage.attach(d['id'],d['revision'],name,mime,raw,kind,actor))
        if route=='remove':return h.respond(200,storage.remove(d['id'],d['revision'],d['file'],actor))
        if route=='extract':
            v=storage.load(d['id']) if d.get('id') else {'id':''}
            return h.respond(200,extraction.extract(v,d.get('files',[]),str(d.get('notes',''))[:30000],bool(d.get('ai'))))
        return h.respond(404,{'error':'Unknown SERV endpoint.'})
    except storage.Conflict as e:return h.respond(409,{'error':str(e)})
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as e:return h.respond(400,{'error':str(e)[:300]})
    except Exception:return h.respond(503,{'error':'SERV operation unavailable. Check database, file format or AI configuration; manual entry remains available.'})
