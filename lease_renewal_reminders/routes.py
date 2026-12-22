"""Private, per-login temporary workbooks. Responses stream directly, never public URLs."""
import base64, secrets, threading, time
from datetime import date
from urllib.parse import urlsplit, quote
from .excel_parser import detect, analyze, summary, parse_date
from .notice_generator import settings, output, pdf_bytes, validate_record, effective_for, date_warning
from .tracking import export_tracker

JOBS={}
LOCK=threading.RLock()
TTL=60*60
MAX_JOBS=12
METHODS={'Affixed to apartment door','Hand-delivered','Emailed','Mailed','Other'}

def body(h):
    import json
    try:n=int(h.headers.get('Content-Length','0'))
    except ValueError:raise ValueError('Invalid request size.')
    if not 0<n<=21*1024*1024:raise ValueError('Request exceeds upload limit (15 MB workbook).')
    try:d=json.loads(h.rfile.read(n))
    except (ValueError,UnicodeError):raise ValueError('Invalid request.')
    if not isinstance(d,dict):raise ValueError('Invalid request.')
    return d

def download(h,data,name,mime,inline=False):
    h.send_response(200)
    h.send_header('Content-Type',mime)
    h.send_header('Content-Length',str(len(data)))
    h.send_header('Content-Disposition',('inline' if inline else 'attachment')+"; filename*=UTF-8''"+quote(name))
    h.end_headers();h.wfile.write(data)

def prune():
    now=time.monotonic()
    for k,v in list(JOBS.items()):
        if v['expires']<=now:JOBS.pop(k,None)

def getjob(h,d):
    j=JOBS.get(str(d.get('job','')))
    if not j or j['owner']!=h.session_token:raise ValueError('Upload session expired or unavailable. Re-upload your latest tracker.')
    j['expires']=time.monotonic()+TTL
    return j

def row_view(job):
    return {'records':job['records'],'summary':summary(job['records']),'generated':sorted(job['generated']),'delivered':sorted(job['delivered'])}

def selected(job,d,s,preview=False):
    ids=d.get('rows',[])
    if not isinstance(ids,list) or any(type(v)!=int for v in ids):raise ValueError('Invalid resident selection.')
    overrides=d.get('overrides',[])
    addresses=d.get('addresses',{})
    if not isinstance(overrides,list) or not isinstance(addresses,dict):raise ValueError('Invalid manual overrides.')
    known={r['row']:r for r in job['records']}
    if any(i not in known for i in ids):raise ValueError('Resident selection changed. Review again.')
    rows=[];units=set();errors=[]
    for i in sorted(set(ids)):
        r=dict(known[i])
        if not r['eligible'] and i not in overrides:errors.append(f'Row {i}: manual inclusion must be confirmed.');continue
        if str(i) in addresses:r['address']=str(addresses[str(i)]).strip()
        try:
            validate_record(r)
            if r['unit'] in units:raise ValueError('Two notices for the same unit; review household.')
            units.add(r['unit'])
        except ValueError as e:errors.append(f'Row {i}: {e}');continue
        if date_warning(r,s) and not d.get('confirm_warnings') and not preview:errors.append(f'Row {i}: acknowledge date/address/rent warnings.');continue
        rows.append(r)
    if errors:raise ValueError(' '.join(errors[:15]))
    if not rows:raise ValueError('Select at least one eligible or manually reviewed resident.')
    if len(rows)>500:raise ValueError('Maximum 500 notices per batch. Select a smaller batch.')
    return rows

def handle(h,method):
    if not getattr(h,'role','') or not getattr(h,'session_token',''):return h.respond(401,{'error':'Sign in first.'})
    if method!='POST':return h.respond(405,{'error':'Use POST.'})
    route=urlsplit(h.path).path.rsplit('/',1)[-1]
    try:
        d=body(h)
        if route=='upload':
            name=str(d.get('filename',''))
            if not name.lower().endswith('.xlsx'):raise ValueError('Upload an Excel .xlsx file.')
            try:data=base64.b64decode(d['file'],validate=True)
            except Exception:raise ValueError('Invalid workbook upload.')
            info=detect(data,d.get('sheet'))
            mapping=info['mapping']
            saved=d.get('remembered',{})
            # Only mapping labels (not workbook data) may be remembered in browser.
            if isinstance(saved,dict):
                labels={x['label']:x['number'] for x in info['columns']}
                for k,v in saved.items():
                    if k in mapping or k not in info['fields'] or v not in labels:continue
                    mapping[k]=labels[v]
            records=[];error=''
            try:records,mapping=analyze(data,info['sheet'],info['header'],mapping)
            except ValueError as e:error=str(e)
            with LOCK:
                prune()
                if len(JOBS)>=MAX_JOBS:raise ValueError('Too many active tracker sessions. Finish or reset another session.')
                jobid=secrets.token_urlsafe(24)
                JOBS[jobid]=dict(owner=h.session_token,expires=time.monotonic()+TTL,data=data,info=info,mapping=mapping,records=records,changes={},generated={},delivered=set())
            return h.respond(200,{'job':jobid,**info,'mapping':mapping,'error':error,'records':records,'summary':summary(records),'generated':[],'delivered':[]})
        with LOCK:
            prune();j=getjob(h,d)
            if route=='reset':
                JOBS.pop(d['job'],None);return h.respond(200,{'ok':True})
            if route=='map-columns':
                if j['changes']:raise ValueError('Download the updated tracker before changing mappings. Re-upload the saved copy to remap.')
                sheet=str(d.get('sheet',''));header=int(d.get('header',1))
                info=detect(j['data'],sheet)
                if d.get('detect'):
                    mapping=info['mapping'];header=info['header']
                else:mapping=d.get('mapping',{})
                error=''
                try:records,mapping=analyze(j['data'],sheet,header,mapping)
                except ValueError as e:
                    if not d.get('detect'):raise
                    records=[];error=str(e)
                info['header']=header
                # Read selected header row labels for mapping UI when header differs.
                if header!=detect(j['data'],sheet)['header']:
                    from .excel_parser import checked_workbook,clean
                    from openpyxl.utils import get_column_letter
                    b=checked_workbook(j['data'])
                    try:
                        vals=next(b[sheet].iter_rows(min_row=header,max_row=header,values_only=True))
                        info['columns']=[{'number':i,'label':f'{get_column_letter(i)} — {clean(v) or "(blank header)"}'} for i,v in enumerate(vals,1)]
                    finally:b.close()
                j.update(info=info,mapping=mapping,records=records,generated={},delivered=set())
                return h.respond(200,{**info,'mapping':mapping,'error':error,**row_view(j)})
            if route=='preview' or route=='generate':
                s=settings(d.get('settings',{}))
                rows=selected(j,d,s,preview=route=='preview')
                if route=='preview':
                    if len(rows)!=1:raise ValueError('Choose exactly one resident for preview.')
                    return download(h,pdf_bytes(rows,s),'preview.pdf','application/pdf',True)
                raw,name,mime=output(rows,s,str(d.get('format','pdf')))
                for r in rows:
                    i=r['row'];j['generated'][i]=s['issue'];r0=next(x for x in j['records'] if x['row']==i)
                    for n in r['source_rows']:
                        j['changes'].setdefault(n,{}).update(generated=date.today().isoformat(),reminder_effective=effective_for(r,s))
                    r0['generated']=date.today().isoformat()
                return download(h,raw,name,mime)
            if route=='mark-delivered':
                ids=d.get('rows',[])
                if not isinstance(ids,list) or not ids or any(type(i)!=int for i in ids):raise ValueError('Select previously generated notices.')
                method_name=str(d.get('method',''))
                if method_name not in METHODS:raise ValueError('Select a delivery method.')
                delivered=parse_date(d.get('delivered_date'))
                if not delivered:raise ValueError('Enter delivery date.')
                followup=parse_date(d.get('followup'))
                notes=str(d.get('notes','')).strip()
                if len(notes)>2000:raise ValueError('Management notes must be under 2,000 characters.')
                known={r['row']:r for r in j['records']}
                for i in set(ids):
                    if i not in j['generated'] or i not in known:raise ValueError(f'Row {i}: generate notice before confirming delivery.')
                    if delivered<j['generated'][i]:raise ValueError(f'Row {i}: delivery date precedes the notice date.')
                count=0
                for i in set(ids):
                    r=known[i]
                    if i in j['delivered'] or r['last']==delivered:continue
                    if r['last'] and r['last']>delivered:continue
                    r['count']+=1;r['last']=delivered;r['method']=method_name
                    if notes:r['notes']=notes
                    if followup:r['followup']=followup
                    for n in r['source_rows']:
                        values={'last':delivered,'count':r['count'],'method':method_name}
                        if notes:values['notes']=notes
                        if followup:values['followup']=followup
                        j['changes'].setdefault(n,{}).update(values)
                    j['delivered'].add(i);count+=1
                return h.respond(200,{'marked':count,**row_view(j)})
            if route=='export-tracker':
                stamp=date.fromisoformat(str(d.get('issue',date.today().isoformat()))).isoformat()
                raw=export_tracker(j['data'],j['info']['sheet'],j['info']['header'],j['mapping'],j['changes'])
                return download(h,raw,'EVMG_Lease_Renewal_Tracker_Updated_'+stamp+'.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            if route=='analyze':return h.respond(200,row_view(j))
            return h.respond(404,{'error':'Unknown reminder action.'})
    except (ValueError,TypeError,KeyError,OverflowError) as e:
        return h.respond(400,{'error':str(e)[:1800]})
    except (BrokenPipeError,ConnectionResetError):return
    except Exception:
        # Intentionally do not log exception messages or request data.
        return h.respond(500,{'error':'Reminder processing failed. Check the workbook, template and installed dependencies.'})
