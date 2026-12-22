"""Small per-role preference documents, never automatic upload of browser state."""
import json,re
from cloud_storage import mongo,cloud
KEYS={'overview','shortlinks','reminder_mapping'}
def get(role,key):
    if key not in KEYS:raise ValueError('Unknown preference.')
    if not cloud():return {'mode':'local','revision':0,'value':None}
    row=mongo().preferences.find_one({'_id':role+':'+key})
    return {'mode':'cloud','revision':row['revision'] if row else 0,'value':row['value'] if row else None}
def save(role,key,value,revision):
    if key not in KEYS or type(revision)!=int or revision<0:raise ValueError('Invalid preference.')
    if len(json.dumps(value).encode())>128000:raise ValueError('Preference exceeds limit.')
    if key=='overview' and (not isinstance(value,dict) or any(k not in {'occupied','pending','target','notes','links','activity','collapsed'} for k in value)):raise ValueError('Invalid dashboard preference.')
    if key=='shortlinks' and not isinstance(value,list):raise ValueError('Invalid link list.')
    if key=='reminder_mapping' and (not isinstance(value,dict) or any(not isinstance(k,str) or type(v)!=int or not 1<=v<=150 for k,v in value.items())):raise ValueError('Invalid column mapping.')
    if not cloud():raise ValueError('Cloud preferences unavailable in local mode.')
    from pymongo.errors import DuplicateKeyError
    c=mongo().preferences;ident=role+':'+key
    if revision==0:
        try:c.insert_one({'_id':ident,'revision':1,'value':value})
        except DuplicateKeyError:return None
    else:
        r=c.update_one({'_id':ident,'revision':revision},{'$set':{'value':value},'$inc':{'revision':1}})
        if not r.modified_count:return None
    return {'revision':revision+1,'value':value,'mode':'cloud'}
