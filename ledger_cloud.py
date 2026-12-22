"""Validated ledger snapshots: Mongo records in batches, atomic manifest switch."""
import json,uuid
from cloud_storage import mongo
from datetime import datetime,timezone
def install(data):
    from bson import BSON
    from pymongo.errors import DuplicateKeyError
    db=mongo();snap=uuid.uuid4().hex
    old=db.ledger_manifest.find_one({'_id':'active'})
    if not data['records'] or data['invalid'] or data['duplicates']:raise ValueError('Import validation failed; existing archive unchanged.')
    docs=[]
    for r in data['records']:
        row={'snapshot':snap,'resident_id':r['id'],'record':json.loads(json.dumps(r,default=str))}
        if len(BSON.encode(row))>12*1024*1024:raise ValueError('A resident ledger exceeds the supported record size.')
        docs.append(row)
    try:
        for i in range(0,len(docs),100):db.ledger_records.insert_many(docs[i:i+100],ordered=True)
    except Exception:
        # Staged snapshot is not referenced; cleanup is safe.
        try:db.ledger_records.delete_many({'snapshot':snap})
        except Exception:pass
        raise
    manifest={'snapshot':snap,'updated':data['updated'],'count':len(docs),'invalid':[],'duplicates':0}
    if old:
        result=db.ledger_manifest.update_one({'_id':'active','snapshot':old['snapshot']},{'$set':manifest})
        if not result.modified_count:
            db.ledger_records.delete_many({'snapshot':snap});raise ValueError('Another archive was installed. Reload and retry.')
    else:
        try:db.ledger_manifest.insert_one({'_id':'active',**manifest})
        except DuplicateKeyError:
            db.ledger_records.delete_many({'snapshot':snap});raise ValueError('Another archive was installed. Reload and retry.') from None
    # Atomic pointer was switched. Old archive is no longer needed; readers retry on a concurrent import.
    if old:
        try:db.ledger_records.delete_many({"snapshot":old["snapshot"]})
        except Exception:pass # offline audit reports inactive records
def load():
    db=mongo()
    for _ in range(2):
        m=db.ledger_manifest.find_one({'_id':'active'})
        if not m:raise FileNotFoundError('No ledger archive')
        records=[d['record'] for d in db.ledger_records.find({'snapshot':m['snapshot']})]
        if len(records)==m['count']:return {'records':records,'updated':m['updated'],'invalid':[],'duplicates':0}
    raise RuntimeError('Ledger snapshot incomplete.')
