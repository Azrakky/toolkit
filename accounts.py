"""Preserve legacy local accounts; cloud accounts are salted hashes in MongoDB."""
import os,hmac,secrets,re
from accounts_local import hashpw, db
from cloud_storage import cloud,mongo
import accounts_local as local

def env_credentials(role):
    if role=='admin':
        old_user=os.getenv('UTILITYHUB_USERNAME',''); old_pass=os.getenv('UTILITYHUB_PASSWORD','')
        return os.getenv('ADMIN_USERNAME') or old_user, os.getenv('ADMIN_PASSWORD') or old_pass
    return os.getenv('UTILITYHUB_ASSISTANT_USERNAME',''),os.getenv('UTILITYHUB_ASSISTANT_PASSWORD','')

def exists(role):
    return bool(mongo().accounts.find_one({'_id':role})) if cloud() else local.exists(role)

def valid_account(u,p):
    if not re.fullmatch(r'[A-Za-z0-9_.@-]{3,80}',u) or not 16<=len(p)<=256:
        raise ValueError('Username must be 3–80 characters; password 16–256 characters.')

def make_account(role,u,p):
    valid_account(u,p);salt=secrets.token_hex(16)
    return {'_id':role,'username':u,'username_norm':u.casefold(),'salt':salt,'digest':hashpw(p,salt)}

def bootstrap():
    if not cloud():return
    # Existing or migrated accounts always win. Never reset hashes from environment.
    for role in ('admin','assistant'):
        if exists(role):continue
        u,p=env_credentials(role)
        if not u and not p:continue
        from pymongo.errors import DuplicateKeyError
        try:mongo().accounts.insert_one(make_account(role,u,p))
        except DuplicateKeyError:
            if not exists(role):raise RuntimeError('Account username already in use.')

def verify(role,u,p):
    if not cloud():
        if local.exists(role):return local.verify(role,u,p)
        a,b=env_credentials(role);return bool(a and 16<=len(b)<=256 and len(u)<=80 and len(p)<=256 and hmac.compare_digest(a.encode(),u.encode()) and hmac.compare_digest(b.encode(),p.encode()))
    if len(p)>256 or len(u)>80:return False
    row=mongo().accounts.find_one({'_id':role})
    return bool(row and hmac.compare_digest(row['username_norm'].encode(),u.casefold().encode()) and hmac.compare_digest(row['digest'],hashpw(p,row['salt'])))

def create(role,u,p,code=''):
    if not cloud():return local.create(role,u,p,code)
    if role not in ('admin','assistant'):raise ValueError('Invalid role.')
    if role=='admin':
        # Cloud bootstrap is environment/migration only. No Internet-facing administrator registration.
        raise ValueError('Administrator is configured by the deployment owner.')
    from pymongo.errors import DuplicateKeyError
    try:mongo().accounts.insert_one(make_account(role,u,p))
    except DuplicateKeyError:raise ValueError('Account or username already exists.') from None

def verify_password(role,p):
    if not cloud():
        if local.exists(role):return local.verify_password(role,p)
        return verify(role,env_credentials(role)[0],p)
    row=mongo().accounts.find_one({'_id':role})
    return bool(row and verify(role,row['username'],p))
