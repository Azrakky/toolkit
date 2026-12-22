"""Offline, explicit Toolkit migration/backup. Never imports legacy C&H invoices."""
import argparse,sqlite3,shutil,json,os,hashlib,re
from pathlib import Path
from contextlib import closing
from dotenv import load_dotenv
load_dotenv(Path(__file__).parent/'.env',override=False)
from cloud_storage import cloud,mongo,initialize,put_object,get_object,s3,bucket_name

SQL_FILES=('accounts.sqlite3','serv.sqlite3','ch_invoices.sqlite3')
COLLECTIONS=('accounts','settings','preferences','serv_records','ledger_manifest','ledger_records','private_files')
def ro(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
def local_backup(source,dest,settings=None):
    if not source.is_dir():raise ValueError('Legacy data directory not found.')
    dest.mkdir(mode=0o700,parents=True,exist_ok=False)
    for name in SQL_FILES:
        src=source/name
        if src.is_file():
            with closing(ro(src)) as c, closing(sqlite3.connect(dest/name)) as out:c.backup(out)
    for name in ('resident_ledgers.json','settings.json'):
        src=Path(settings) if name=='settings.json' and settings else source/name
        if src.is_file():shutil.copy2(src,dest/name)
    print('Private local backup created. Keep encrypted/off GitHub. Legacy C&H DB is backup-only.')

def inventory(source):
    if not source.is_dir():raise ValueError('Backup source directory not found.')
    accounts=[];serv=[];ledger=None;settings=None;orphan=0
    if (source/'accounts.sqlite3').is_file():
        with closing(ro(source/'accounts.sqlite3')) as c:
            for role,user,salt,digest in c.execute('SELECT role,username,salt,digest FROM accounts'):
                if role not in ('admin','assistant') or not re.fullmatch('[0-9a-f]{32}',salt) or not re.fullmatch('[0-9a-f]{64}',digest):raise ValueError('Invalid legacy account hash.')
                accounts.append({'_id':role,'username':user,'username_norm':user.casefold(),'salt':salt,'digest':digest})
    if (source/'serv.sqlite3').is_file():
        with closing(ro(source/'serv.sqlite3')) as c:
            for rid,rev,text,updated in c.execute('SELECT id,revision,data,updated FROM records'):
                if not re.fullmatch('[0-9a-f]{32}',rid):raise ValueError('Invalid legacy SERV ID.')
                d=json.loads(text);ids={a['id'] for a in d['attachments']};files={};blobs=[]
                for fid,name,mime,data in c.execute('SELECT id,name,mime,data FROM files WHERE record_id=?',(rid,)):
                    if fid not in ids:orphan+=1;continue
                    if not re.fullmatch('[0-9a-f]{32}',fid):raise ValueError('Invalid attachment ID.')
                    key=f'toolkit/serv/{rid}/{fid}'
                    files[fid]={'key':key,'name':name,'mime':mime,'size':len(data),'sha256':hashlib.sha256(data).hexdigest()}
                    blobs.append((key,data,mime))
                if set(files)!=ids:raise ValueError('Legacy SERV record has missing attachments; repair backup first.')
                hist=[dict(zip(('at','actor','message'),r)) for r in c.execute('SELECT at,actor,message FROM history WHERE record_id=? ORDER BY rowid',(rid,))]
                serv.append(({'_id':rid,'revision':rev,'data':d,'updated':updated,'files':files,'history':hist},blobs))
    if (source/'resident_ledgers.json').is_file():
        ledger=json.loads((source/'resident_ledgers.json').read_text(encoding='utf8'))
        if not ledger.get('records') or ledger.get('invalid') or ledger.get('duplicates'):raise ValueError('Legacy ledger archive invalid.')
    if (source/'settings.json').is_file():
        settings=json.loads((source/'settings.json').read_text(encoding='utf8'))
        if not isinstance(settings,dict):raise ValueError('Invalid settings.')
    return accounts,serv,ledger,settings,orphan

def identical_or_insert(col,row,apply):
    old=col.find_one({'_id':row['_id']})
    if old is not None:
        if old!=row:raise ValueError('Target record already exists with different data. Stop; no overwrite.')
        return
    if apply:col.insert_one(row)

def migrate(source,apply=False):
    a,s,l,settings,orphan=inventory(source)
    print('Validated source:',len(a),'accounts,',len(s),'SERV records,',sum(len(b) for _,b in s),'referenced attachments,',len(l['records']) if l else 0,'ledger records.')
    print(orphan,'unreferenced legacy SERV files retained only in local backup; C&H database never imported.')
    if not apply:return
    if not cloud():raise ValueError('Set STORAGE_MODE=cloud before applying.')
    initialize(bootstrap_accounts=False);db=mongo()
    # Preflight all existing targets before any write.
    for row in a:identical_or_insert(db.accounts,row,False)
    for row,_ in s:identical_or_insert(db.serv_records,row,False)
    if settings:
        row={'_id':'application','display_name':settings.get('display_name','UtilityHub')}
        identical_or_insert(db.settings,row,False)
    if l and db.ledger_manifest.find_one({'_id':'active'}):
        from ledger_cloud import load
        current=load()
        def compare(v):return sorted((r['id'],json.dumps(r,sort_keys=True,default=str)) for r in v['records'])
        if current['updated']!=l['updated'] or compare(current)!=compare(l):raise ValueError('Different ledger already active; stop.')
    for row in a:identical_or_insert(db.accounts,row,True)
    for row,blobs in s:
        if not db.serv_records.find_one({'_id':row['_id']}):
            for key,data,mime in blobs:
                # Deterministic keys for idempotence; only upload if absent.
                from botocore.exceptions import ClientError
                try:existing=get_object(key)
                except ClientError as e:
                    if str(e.response.get('Error',{}).get('Code','')) not in ('NoSuchKey','404','NotFound'):raise
                    put_object(key,data,mime);existing=get_object(key)
                if hashlib.sha256(existing).digest()!=hashlib.sha256(data).digest():raise ValueError('Existing object conflicts with migration.')
            identical_or_insert(db.serv_records,row,True)
        for meta in row['files'].values():get_object(meta['key'],meta['sha256'])
    if settings:identical_or_insert(db.settings,{'_id':'application','display_name':settings.get('display_name','UtilityHub')},True)
    if l and not db.ledger_manifest.find_one({'_id':'active'}):
        from ledger_cloud import install
        install(l)
    print('Migration verified. No source files changed; retain backup.')

def cloud_backup(dest):
    from bson import json_util
    if not cloud():raise ValueError('Set STORAGE_MODE=cloud.')
    if dest.exists():raise ValueError('Backup destination must be new.')
    dest.mkdir(mode=0o700,parents=True);db=mongo()
    refs={}
    for name in COLLECTIONS:
        with (dest/(name+'.jsonl')).open('w',encoding='utf8') as f:
            for row in db[name].find():
                f.write(json_util.dumps(row)+'\n')
                if name=='serv_records':
                    for v in row.get('files',{}).values():refs[v['key']]=v['sha256']
                if name=='private_files':refs[row['key']]=row['sha256']
    for key,digest in refs.items():
        if not re.fullmatch(r'toolkit/[A-Za-z0-9_/-]+',key) or '..' in key:raise ValueError('Unsafe object key.')
        out=dest/'objects'/key;out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(get_object(key,digest))
    (dest/'COMPLETE').write_text('Verified referenced object digests.\n',encoding='utf8')
    print('Cloud backup complete:',len(refs),'verified objects. Store securely offline.')

def audit():
    db=mongo();refs=set()
    for row in db.serv_records.find():
        refs.update(v['key'] for v in row.get('files',{}).values())
    refs.update(v['key'] for v in db.private_files.find())
    actual=set()
    paginator=s3().get_paginator('list_objects_v2')
    for page in paginator.paginate(Bucket=bucket_name(),Prefix='toolkit/'):
        actual.update(v['Key'] for v in page.get('Contents',[]))
    active=db.ledger_manifest.find_one({'_id':'active'}) or {}
    print('Referenced objects:',len(refs),'missing:',len(refs-actual),'unreferenced:',len(actual-refs))
    print('Inactive ledger records:',db.ledger_records.count_documents({'snapshot':{'$ne':active.get('snapshot')}}))
    print('Audit is read-only. Keep backup and reconcile before removing anything.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='action',required=True)
    b=sub.add_parser('backup-local');b.add_argument('--source',type=Path,required=True);b.add_argument('--dest',type=Path,required=True);b.add_argument('--settings',type=Path)
    m=sub.add_parser('migrate');m.add_argument('--source',type=Path,required=True);m.add_argument('--apply',action='store_true')
    b=sub.add_parser('backup-cloud');b.add_argument('--dest',type=Path,required=True)
    sub.add_parser('audit')
    args=p.parse_args()
    try:
        if args.action=='backup-local':local_backup(args.source,args.dest,args.settings)
        elif args.action=='migrate':migrate(args.source,args.apply)
        elif args.action=='backup-cloud':cloud_backup(args.dest)
        elif args.action=='audit':
            if not cloud():raise ValueError('Set STORAGE_MODE=cloud.')
            audit()
    except ValueError as exc:
        print('Stopped:',str(exc));raise SystemExit(1)
    except Exception:
        print('Stopped safely: check source, cloud credentials, access and storage. Do not delete backups.');raise SystemExit(1)
