"""Atomic revision-based SERV records; object bytes never enter MongoDB."""
import uuid,copy
from cloud_storage import mongo,put_object,get_object,delete_object
from .model import clean,summary
from .local_storage import Conflict,now

def collection():return mongo().serv_records
def view(row):
    d=copy.deepcopy(row['data'])
    meta=row.get('files',{})
    d['attachments']=[{**a,**{k:v for k,v in meta[a['id']].items() if k in ('name','mime','size')}} for a in d['attachments'] if a['id'] in meta]
    return {**d,'id':row['_id'],'revision':row['revision'],'updated':row['updated'],'summary':summary(d),'history':list(reversed(row.get('history',[])))}
def get(rid):
    row=collection().find_one({'_id':rid})
    if not row:raise ValueError('Record not found.')
    return row
def load(rid):return view(get(rid))
def listing():
    return [{'id':r['_id'],'revision':r['revision'],'updated':r['updated'],'title':r['data'].get('title'),'property':r['data']['property'],'status':r['data']['status'],'priority':r['data']['priority'],'summary':summary(r['data'])} for r in collection().find().sort('updated',-1)]
def change(row,d,files,actor,message):
    from pymongo import ReturnDocument
    if len(row.get('history',[]))>=10000:raise ValueError('History limit reached; export and contact administrator.')
    result=collection().find_one_and_update({'_id':row['_id'],'revision':row['revision']},
        {'$set':{'data':d,'files':files,'updated':now()},'$inc':{'revision':1},
         '$push':{'history':{'at':now(),'actor':actor,'message':message}}},return_document=ReturnDocument.AFTER)
    if result is None:raise Conflict('This record changed on another device. Reload it before saving.')
    return view(result)
def save(raw,actor):
    d=clean(raw)
    from bson import BSON
    if len(BSON.encode(d))>8*1024*1024:raise ValueError('SERV record exceeds 8 MB metadata limit.')
    if not raw.get('id'):
        rid=uuid.uuid4().hex;d['attachments']=[]
        row={'_id':rid,'revision':1,'data':d,'files':{},'updated':now(),'history':[{'at':now(),'actor':actor,'message':'Draft created'}]}
        collection().insert_one(row);return view(row)
    row=get(raw['id'])
    if raw.get('revision')!=row['revision']:raise Conflict('This record changed on another device. Reload it before saving.')
    if not all(a['id'] in row['files'] for a in d['attachments']):raise ValueError('Invalid attachment reference.')
    # Only dedicated Remove operation can remove stored files.
    if set(a['id'] for a in d['attachments'])!=set(row['files']):raise ValueError('Use Remove attachment to remove files.')
    old=row['data'];message=f"Status changed: {old['status']} → {d['status']}" if old['status']!=d['status'] else 'Record edited'
    if old.get('approved')!=d.get('approved') or old.get('approval_notes')!=d.get('approval_notes'):message+='; approval details updated'
    if [v.get('payments') for v in old['vendors']]!=[v.get('payments') for v in d['vendors']]:message+='; payment schedule updated'
    return change(row,d,row['files'],actor,message)
def attach(rid,revision,name,mime,data,kind,actor):
    row=get(rid)
    if row['revision']!=revision:raise Conflict('Record changed. Reload before adding files.')
    files=copy.deepcopy(row['files'])
    if len(files)>=100 or sum(a['size'] for a in files.values())+len(data)>100*1024*1024:raise ValueError('Maximum 100 attachments / 100 MB per request.')
    fid=uuid.uuid4().hex;key=f'toolkit/serv/{rid}/{fid}'
    digest=put_object(key,data,mime)
    files[fid]={'key':key,'name':name,'mime':mime,'size':len(data),'sha256':digest}
    d=copy.deepcopy(row['data']);d['attachments'].append({'id':fid,'kind':kind,'caption':name})
    try:return change(row,d,files,actor,'Added attachment: '+name)
    except Conflict:
        # Definite CAS failure: safe to delete only our newly generated object.
        try:delete_object(key)
        except Exception:pass
        raise
    # If DB outcome is uncertain, leave object intact rather than risk deleting a committed file.
def remove(rid,revision,fid,actor):
    row=get(rid)
    if row['revision']!=revision:raise Conflict('Record changed. Reload before removing files.')
    files=copy.deepcopy(row['files'])
    if fid not in files:raise ValueError('Attachment not found.')
    meta=files.pop(fid);d=copy.deepcopy(row['data']);d['attachments']=[a for a in d['attachments'] if a['id']!=fid]
    result=change(row,d,files,actor,'Removed attachment')
    # Unreferenced objects are reported by the offline audit if this deletion fails.
    try:delete_object(meta['key'])
    except Exception:pass
    return result
def file(rid,fid):
    meta=get(rid)['files'].get(fid)
    if not meta:raise ValueError('Attachment not found.')
    return meta['name'],meta['mime'],get_object(meta['key'],meta['sha256'])
