"""Toolkit-only storage adapters. Cloud mode never falls back to local storage."""
import os, re, hashlib, json, uuid, hmac, time
from datetime import datetime, timezone, timedelta
from functools import lru_cache
from pathlib import Path

def cloud():
    mode=os.getenv('STORAGE_MODE','cloud' if os.getenv('RENDER') else 'local').strip().lower()
    if os.getenv('RENDER') and mode!='cloud':raise RuntimeError('Render requires cloud storage; refusing ephemeral local mode.')
    if mode not in ('local','cloud'): raise RuntimeError('STORAGE_MODE must be local or cloud')
    return mode=='cloud'

def utc(): return datetime.now(timezone.utc)

def required(key):
    value=os.getenv(key,'').strip()
    if not value: raise RuntimeError('Missing configuration: '+key)
    return value

def database_name():
    name=required('MONGODB_DATABASE')
    if not re.fullmatch(r'(?:utilityhub|toolkit)(?:_[a-z0-9]+)*',name):
        raise RuntimeError('Use a dedicated lowercase Toolkit database (recommended utilityhub).')
    return name

def bucket_name():
    name=required('B2_BUCKET')
    if name!='ToolkitPrivateFiles': raise RuntimeError('Use the dedicated private ToolkitPrivateFiles bucket.')
    return name

@lru_cache(maxsize=1)
def mongo():
    from pymongo import MongoClient
    uri=required('MONGODB_URI')
    if not uri.startswith(('mongodb+srv://','mongodb://')):raise RuntimeError('Invalid MongoDB connection string.')
    # Force TLS; no insecure certificate overrides or local fallback.
    client=MongoClient(uri,tls=True,tlsAllowInvalidCertificates=False,tlsAllowInvalidHostnames=False,
                       serverSelectionTimeoutMS=8000,connectTimeoutMS=8000,socketTimeoutMS=30000,
                       maxPoolSize=15, appname='UtilityHub')
    return client[database_name()]

def b2_endpoint():
    """Accept only Backblaze's HTTPS regional S3 endpoint, with no bucket or URL parameters."""
    raw=required('B2_ENDPOINT')
    match=re.fullmatch(r'(?:https://)?s3\.([a-z0-9]+(?:-[a-z0-9]+)+)\.backblazeb2\.com/?',raw)
    if not match:
        raise RuntimeError('Use the B2 S3 endpoint from the bucket page (s3.<region>.backblazeb2.com).')
    region=match.group(1)
    return f'https://s3.{region}.backblazeb2.com',region

@lru_cache(maxsize=1)
def s3():
    import boto3
    from botocore.config import Config
    endpoint,region=b2_endpoint()
    return boto3.client('s3',endpoint_url=endpoint,
        region_name=region,aws_access_key_id=required('B2_KEY_ID'),aws_secret_access_key=required('B2_APPLICATION_KEY'),
        config=Config(signature_version='s3v4',s3={'addressing_style':'path'},connect_timeout=8,read_timeout=60,
                      retries={'max_attempts':3,'mode':'standard'},request_checksum_calculation='when_required',
                      response_checksum_validation='when_required'))

def verify_private_bucket():
    name=bucket_name()
    s3().head_bucket(Bucket=name)
    # Backblaze grants public READ through an AllUsers group. A private bucket
    # should grant access only to the canonical bucket owner, never a group.
    acl=s3().get_bucket_acl(Bucket=name)
    owner=acl.get('Owner',{}).get('ID')
    grants=acl.get('Grants',[])
    if not owner or not grants or not all(
        g.get('Grantee',{}).get('Type')=='CanonicalUser' and
        g['Grantee'].get('ID')==owner for g in grants
    ):
        raise RuntimeError('Backblaze bucket must be private (owner-only ACL).')

def put_object(key, data, mime):
    if not key.startswith('toolkit/'): raise ValueError('Invalid storage key.')
    s3().put_object(Bucket=bucket_name(),Key=key,Body=data,ContentType=mime,
                    ServerSideEncryption='AES256',Metadata={'sha256':hashlib.sha256(data).hexdigest()})
    return hashlib.sha256(data).hexdigest()

def get_object(key, expected=None):
    if not key.startswith('toolkit/'): raise ValueError('Invalid storage key.')
    body=s3().get_object(Bucket=bucket_name(),Key=key)['Body']
    try: raw=body.read()
    finally: body.close()
    if expected and not hmac.compare_digest(hashlib.sha256(raw).hexdigest(),expected):
        raise RuntimeError('Stored file integrity check failed.')
    return raw

def delete_object(key):
    if not key.startswith('toolkit/'):raise ValueError('Invalid storage key.')
    s3().delete_object(Bucket=bucket_name(),Key=key)

def token_id(token):
    return hmac.new(required('SESSION_SECRET').encode(),token.encode(),hashlib.sha256).hexdigest()

def initialize(bootstrap_accounts=True):
    if not cloud():return
    if len(required('SESSION_SECRET'))<32:raise RuntimeError('SESSION_SECRET must be at least 32 characters.')
    if os.getenv('COOKIE_SECURE','1')!='1':raise RuntimeError('Cloud mode requires COOKIE_SECURE=1.')
    db=mongo()
    db.command('ping')
    db.accounts.create_index('username_norm',unique=True)
    db.sessions.create_index('expires',expireAfterSeconds=0)
    db.login_limits.create_index('expires',expireAfterSeconds=0)
    db.ledger_records.create_index([('snapshot',1),('resident_id',1)],unique=True)
    db.serv_records.create_index('updated')
    db.private_files.create_index('created')
    # Read-only bucket privacy validation. No automatic bucket creation or ACL changes.
    verify_private_bucket()
    if bootstrap_accounts:
        from accounts import bootstrap
        bootstrap()
        if not db.accounts.find_one({'_id':'admin'}):raise RuntimeError('Administrator not configured.')

def health():
    if not cloud():return {'mode':'local','database':'local','objects':'local'}
    # Mongo and bucket checks report categories, never secrets or connection strings.
    result={'mode':'cloud','database':'unavailable','objects':'unavailable'}
    try:mongo().command('ping');result['database']='ready'
    except Exception:pass
    try:verify_private_bucket();result['objects']='ready'
    except Exception:pass
    return result
