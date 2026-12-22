import os, sqlite3, json, uuid
from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone
from .model import clean, summary

def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def connect():
    root=Path(os.getenv('SERV_DATA_DIR') or ('/data' if os.getenv('RAILWAY_ENVIRONMENT') else str(Path(__file__).resolve().parents[1]/'private_data')))
    root.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(root/'serv.sqlite3', timeout=20)
    c.execute('PRAGMA foreign_keys=ON')
    c.executescript('''CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY, revision INTEGER NOT NULL, data TEXT NOT NULL, updated TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY, record_id TEXT NOT NULL REFERENCES records(id) ON DELETE CASCADE, name TEXT NOT NULL, mime TEXT NOT NULL, data BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS history(record_id TEXT NOT NULL REFERENCES records(id) ON DELETE CASCADE, at TEXT NOT NULL, actor TEXT NOT NULL, message TEXT NOT NULL);''')
    return c
def get(c,rid):
    row=c.execute('SELECT revision,data,updated FROM records WHERE id=?',(rid,)).fetchone()
    if not row:raise ValueError('Record not found.')
    d=json.loads(row[1])
    meta={r[0]:{'name':r[1],'mime':r[2],'size':r[3]} for r in c.execute('SELECT id,name,mime,length(data) FROM files WHERE record_id=?',(rid,))}
    d['attachments']=[{**a,**meta[a['id']]} for a in d['attachments'] if a['id'] in meta]
    return {**d,'id':rid,'revision':row[0],'updated':row[2],'summary':summary(d),'history':[dict(zip(('at','actor','message'),r)) for r in c.execute('SELECT at,actor,message FROM history WHERE record_id=? ORDER BY rowid DESC',(rid,))]}
def load(rid):
    with closing(connect()) as c:return get(c,rid)
def save(raw,actor):
    d=clean(raw);rid=raw.get('id') or uuid.uuid4().hex
    with closing(connect()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        prev=c.execute('SELECT revision,data FROM records WHERE id=?',(rid,)).fetchone()
        if prev:
            if raw.get('revision')!=prev[0]:raise Conflict('This record changed on another device. Reload it before saving.')
            allowed={x[0] for x in c.execute('SELECT id FROM files WHERE record_id=?',(rid,))}
            if not all(a['id'] in allowed for a in d['attachments']):raise ValueError('Invalid attachment reference.')
            old=json.loads(prev[1]);rev=prev[0]+1
            c.execute('UPDATE records SET revision=?,data=?,updated=? WHERE id=?',(rev,json.dumps(d),now(),rid))
            message=f"Status changed: {old['status']} → {d['status']}" if old['status']!=d['status'] else 'Record edited'
            if old.get('approved')!=d.get('approved') or old.get('approval_notes')!=d.get('approval_notes'):message+='; approval details updated'
            if [v.get('payments') for v in old['vendors']]!=[v.get('payments') for v in d['vendors']]:message+='; payment schedule updated'
        else:
            if raw.get('id'):raise ValueError('Record not found.')
            d['attachments']=[];c.execute('INSERT INTO records VALUES(?,?,?,?)',(rid,1,json.dumps(d),now()));message='Draft created'
        c.execute('INSERT INTO history VALUES(?,?,?,?)',(rid,now(),actor,message))
        return get(c,rid)
def listing():
    with closing(connect()) as c:
        return [{'id':rid,'revision':rev,'updated':updated,'title':d.get('title'),'property':d['property'],'status':d['status'],'priority':d['priority'],'summary':summary(d)} for rid,rev,raw,updated in c.execute('SELECT id,revision,data,updated FROM records ORDER BY updated DESC') for d in [json.loads(raw)]]
def attach(rid,revision,name,mime,data,kind,actor):
    with closing(connect()) as c,c:
        c.execute('BEGIN IMMEDIATE');d=get(c,rid)
        if d['revision']!=revision:raise Conflict('Record changed. Reload before adding files.')
        if len(d['attachments'])>=100:raise ValueError('Maximum 100 attachments per request.')
        total=c.execute('SELECT COALESCE(SUM(length(data)),0) FROM files WHERE record_id=?',(rid,)).fetchone()[0]
        if total+len(data)>100*1024*1024:raise ValueError('Maximum total attachment size is 100 MB.')
        fid=uuid.uuid4().hex
        c.execute('INSERT INTO files VALUES(?,?,?,?,?)',(fid,rid,name,mime,data))
        d['attachments'].append({'id':fid,'kind':kind,'caption':name})
        c.execute('UPDATE records SET revision=revision+1,data=?,updated=? WHERE id=?',(json.dumps(clean(d)),now(),rid))
        c.execute('INSERT INTO history VALUES(?,?,?,?)',(rid,now(),actor,'Added attachment: '+name))
        return get(c,rid)
def remove(rid,revision,fid,actor):
    with closing(connect()) as c,c:
        c.execute('BEGIN IMMEDIATE');d=get(c,rid)
        if d['revision']!=revision:raise Conflict('Record changed. Reload before removing files.')
        if not c.execute('DELETE FROM files WHERE id=? AND record_id=?',(fid,rid)).rowcount:raise ValueError('Attachment not found.')
        d['attachments']=[a for a in d['attachments'] if a['id']!=fid]
        c.execute('UPDATE records SET revision=revision+1,data=?,updated=? WHERE id=?',(json.dumps(clean(d)),now(),rid))
        c.execute('INSERT INTO history VALUES(?,?,?,?)',(rid,now(),actor,'Removed attachment'))
        return get(c,rid)
def file(rid,fid):
    with closing(connect()) as c:
        row=c.execute('SELECT name,mime,data FROM files WHERE record_id=? AND id=?',(rid,fid)).fetchone()
        if not row:raise ValueError('Attachment not found.')
        return row
class Conflict(ValueError):pass
