import os, hmac, secrets, time, threading, json, base64, io
from http.cookies import SimpleCookie
from urllib.parse import urlsplit
from PIL import Image, ImageChops
from cloud_storage import cloud, mongo, token_id, utc
from datetime import timedelta
SESSIONS={}; ATTEMPTS=[]; LOCK=threading.Lock()
def credentials(role):
    prefix='UTILITYHUB_' if role=='admin' else 'UTILITYHUB_ASSISTANT_'
    return os.getenv(prefix+'USERNAME',''),os.getenv(prefix+'PASSWORD','')
from accounts import verify as valid, create, exists, verify_password
def read(h,limit=300000):
    n=int(h.headers.get('Content-Length','0'))
    if not 0<n<=limit: raise ValueError('Invalid request size')
    return json.loads(h.rfile.read(n))
def cookie(h,token,age):
    secure='; Secure' if cloud() or os.getenv('COOKIE_SECURE')=='1' or (os.getenv('COOKIE_SECURE') is None and (os.getenv('PORT') or os.getenv('RAILWAY_ENVIRONMENT'))) else ''
    h.send_header('Set-Cookie',f'uh_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}'+secure)
def redirect(h,path,token=None):
    h.send_response(303);h.send_header('Location',path)
    if token is not None:cookie(h,token,28800 if token else 0)
    h.send_header('Content-Length','0');h.end_headers()
def limited():
    if cloud():
        from pymongo import ReturnDocument
        from pymongo.errors import DuplicateKeyError
        stamp=int(time.time()//60)
        try:
            row=mongo().login_limits.find_one_and_update({'_id':str(stamp)}, {'$inc':{'count':1},'$setOnInsert':{'expires':utc()+timedelta(minutes=2)}},upsert=True,return_document=ReturnDocument.AFTER)
        except DuplicateKeyError:
            row=mongo().login_limits.find_one_and_update({'_id':str(stamp)}, {'$inc':{'count':1}},return_document=ReturnDocument.AFTER)
        return row['count']>15
    with LOCK:
        now=time.monotonic();ATTEMPTS[:]=[t for t in ATTEMPTS if now-t<60]
        if len(ATTEMPTS)>=15:return True
        ATTEMPTS.append(now);return False
def gate(h):
    route=urlsplit(h.path).path
    try:
        c=SimpleCookie(h.headers.get('Cookie','')); token=c['uh_session'].value
    except Exception:token=''
    if route=='/api/health' and h.command=='GET':return True
    if route=='/login.html' and h.command=='GET':return True
    if cloud():
        try:
            row=mongo().sessions.find_one({'_id':token_id(token),'expires':{'$gt':utc()}}) if token and len(token)<=100 else None
            role=row['role'] if row else ''
        except Exception:
            h.respond(503,{'error':'Account storage unavailable. Try again later.'});return False
    else:
        with LOCK:
            now=time.monotonic()
            for k,v in list(SESSIONS.items()):
                if v[1]<=now:SESSIONS.pop(k,None)
            role=SESSIONS.get(token,('',0))[0]
    h.role=role;h.session_token=token
    if route=='/api/health' and h.command=='GET':return True
    if route=='/login.html' and h.command=='GET':return True
    if route=='/api/register' and h.command=='POST':
        try:
            if limited():h.respond(429,{'error':'Try again in one minute.'});return False
            d=read(h,8192)
            create('admin',str(d.get('username','')),str(d.get('password','')),str(d.get('code','')))
            if cloud():mongo().sessions.delete_many({})
            else:
                with LOCK:SESSIONS.clear()
            h.respond(201,{'ok':True})
        except ValueError as e:h.respond(400,{'error':str(e)})
        except Exception:h.respond(503,{'error':'Account storage unavailable.'})
        return False
    if route=='/api/accounts/assistant' and h.command=='POST':
        if role!='admin':h.respond(403,{'error':'Administrator access required.'});return False
        try:
            d=read(h,8192)
            create('assistant',str(d.get('username','')),str(d.get('password','')))
            if cloud():mongo().sessions.delete_many({'role':'assistant'})
            else:
                with LOCK:
                    for k,v in list(SESSIONS.items()):
                        if v[0]=='assistant':SESSIONS.pop(k,None)
            h.respond(201,{'ok':True})
        except ValueError as e:h.respond(400,{'error':str(e)})
        except Exception:h.respond(503,{'error':'Account storage unavailable.'})
        return False
    if route=='/api/login'  and h.command=='POST':
        try:
            if limited():h.respond(429,{'error':'Try again in one minute.'});return False
            d=read(h,8192);r=next((r for r in ('admin','assistant') if valid(r,str(d.get('username','')),str(d.get('password','')))),None)
            if not r:h.respond(401,{'error':'Incorrect credentials or account not configured.'});return False
            t=secrets.token_urlsafe(32)
            if cloud():mongo().sessions.insert_one({'_id':token_id(t),'role':r,'expires':utc()+timedelta(hours=8)})
            else:
                with LOCK:SESSIONS[t]=(r,time.monotonic()+28800)
            h.send_response(200);cookie(h,t,28800);h.send_header('Content-Type','application/json');h.end_headers();h.wfile.write(b'{"ok":true}');return False
        except (ValueError,TypeError,KeyError):h.respond(400,{'error':'Invalid login request'});return False
        except Exception:h.respond(503,{'error':'Account storage unavailable.'});return False
    if not role:
        if route.startswith('/api/'):h.respond(401,{'error':'Sign in first.'})
        else:redirect(h,'/login.html')
        return False
    if route=='/api/logout' and h.command=='POST':
        if cloud():
            try:mongo().sessions.delete_one({'_id':token_id(token)})
            except Exception:h.respond(503,{'error':'Unable to revoke session. Try again.'});return False
        else:
            with LOCK:SESSIONS.pop(token,None)
        from lease_renewal_reminders import routes
        with routes.LOCK:
            for k,v in list(routes.JOBS.items()):
                if v['owner']==token:routes.JOBS.pop(k,None)
        redirect(h,'/login.html','');return False
    if route=='/api/me':h.respond(200,{'role':role,'storage_mode':'cloud' if cloud() else 'local'});return False
    if route.startswith(('/api/ch-invoices','/gadgets/ch-invoice')):
        h.respond(404,{'error':'Legacy gadget retired; source and prior data retained offline.'});return False
    if role!='admin' and (route.startswith(('/api/ch-invoices','/gadgets/ch-invoice')) or route=='/api/ledgers/update' or (route=='/api/settings' and h.command!='GET')):
        h.respond(403,{'error':'Administrator access required.'});return False
    return True
def authorize_signature(h):
    try:
        if limited():return h.respond(429,{'error':'Try again in one minute.'})
        d=read(h)
        if not verify_password(h.role,str(d.get('password',''))):return h.respond(403,{'error':'Incorrect account password.'})
        if h.role=='assistant' and os.getenv('UTILITYHUB_ASSISTANT_CAN_SIGN')!='yes':return h.respond(403,{'error':'Administrator must authorize assistant signing.'})
        if d.get('mode')=='saved':
            if h.role!='admin':return h.respond(403,{'error':'Saved administrator signature is private.'})
            raw=base64.b64decode(os.getenv('NOTICE_SIGNATURE_BASE64',''),validate=True)
            if not raw:raise ValueError('No saved signature configured.')
        else:
            raw=base64.b64decode(d['image'],validate=True)
            im=Image.open(io.BytesIO(raw));
            if im.format!='PNG' or im.width>1200 or im.height>600:raise ValueError('Invalid signature image.')
            im=im.convert('RGBA');box=im.getchannel('A').getbbox()
            if not box:raise ValueError('Draw or type a signature first.')
            im=im.crop(box);out=io.BytesIO();im.save(out,format='PNG');raw=out.getvalue()
        import __main__ as m
        token=secrets.token_urlsafe(32)
        with m.SIGN_LOCK:
            now=time.monotonic()
            for k,v in list(m.SIGN_TOKENS.items()):
                if v[0]<=now:m.SIGN_TOKENS.pop(k,None)
            m.SIGN_TOKENS[token]=(now+600,h.session_token,raw)
        return h.respond(200,{'token':token})
    except Exception:return h.respond(400,{'error':'Invalid signature or saved signature unavailable.'})
