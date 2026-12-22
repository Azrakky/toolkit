"""Conservative renewal tracker import; no external system changes."""
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
import re, zipfile
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from renewal_generator import renewal_fields

FIELDS = {
 'unit':('Unit','Unit Number','Unit #'), 'name':('Tenant Name','Tenant','Resident','Resident Name','Resident Name(s)'),
 'expiration':('Lease Expiration','Lease Expiration Date','Lease End','Lease End Date'),
 'rent':('Current Rent','Actual Rent','Rent','Monthly Rent'),
 'market':('Market Rent',), 'proposal':('Renewal Proposal Sent','Proposal Sent'),
 'proposal_date':('Renewal Proposal Sent Date','Proposal Sent Date'),
 'selection':('Renewal Selection','Renewal Option','Selected Renewal Option'),
 'selection_date':('Renewal Selection Date','Selection Date'),
 'approved':('Approved Renewal Rent','Approved 12-Month Rent','Proposed 12-Month Rent'),
 'mtm':('Month-to-Month Rent','MTM Rent'), 'sent':('Lease Sent','DocuSign Sent'),
 'sent_date':('Lease Sent Date','DocuSign Sent Date'),
 'signing':('Lease Signing Status','Signing Status','DocuSign Status','Signature Status'),
 'signed_date':('Lease Signed Date','Signed Date'),
 'completed':('Renewal Completed','Completed Renewal'), 'vacate':('Notice to Vacate','NTV'),
 'email':('Resident Email','Email'), 'address':('Property Address','Address'),
 'building':('Building Number','Building'), 'apt':('Apartment Number','Apartment'),
 'last':('Last Reminder Delivered Date','Last Reminder Date'),
 'count':('Reminder Count',), 'notes':('Management Notes','Notes'),
 'effective':('Renewal Effective Date','Approved Renewal Effective Date','Effective Date'),
 'status':('Renewal Status','Resident Status','Status'), 'agreement':('Lease Agreement ID','Agreement ID','Lease ID'),
 'generated':('Last Reminder Generated Date',), 'reminder_effective':('Reminder Effective Date',), 'method':('Delivery Method',),
 'followup':('Follow-up Date','Follow Up Date')
}
REQUIRED = ('unit','name','expiration','rent')
DEFAULTS = {'unit':2,'name':3,'expiration':6,'rent':8}
CATEGORIES = ['No selection','Selected, lease not sent','Sent, unsigned','Partially signed','Pending','Completed','Confirmed month-to-month','Notice to vacate','Excluded','Manual review']
ELIGIBLE = set(CATEGORIES[:5])
MAX_ROWS=5000
MAX_COLS=150

def clean(v):
    if v is None: return ''
    if isinstance(v, (date,datetime)): return v.strftime('%Y-%m-%d')
    return str(v).strip()

def norm(v): return re.sub(r'[^a-z0-9]+','',clean(v).lower())
def status(v): return re.sub(r'[^a-z0-9]+',' ',clean(v).lower()).strip()
ALIASES = {k:{norm(v) for v in vals} for k,vals in FIELDS.items()}

def parse_date(v):
    v=clean(v)
    if not v: return ''
    for fmt in ('%Y-%m-%d','%m/%d/%Y','%m/%d/%y','%m-%d-%Y','%B %d, %Y','%b %d, %Y'):
        try: return datetime.strptime(v,fmt).date().isoformat()
        except ValueError: pass
    raise ValueError('Invalid date')

def money(v):
    if not clean(v): return None
    try: a=Decimal(clean(v).replace('$','').replace(',',''))
    except InvalidOperation: raise ValueError('Invalid rent')
    if not a.is_finite() or a<=0 or a>1000000: raise ValueError('Invalid rent')
    return a.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)

def currency(a): return f'${a:,.2f}' if a is not None else ''

def checked_workbook(data, data_only=True):
    if len(data)>15*1024*1024: raise ValueError('Workbook exceeds 15 MB.')
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            if len(z.infolist())>3000 or sum(x.file_size for x in z.infolist())>80*1024*1024: raise ValueError('Workbook is too large.')
            if 'xl/workbook.xml' not in z.namelist(): raise ValueError('Upload a valid .xlsx workbook.')
        return load_workbook(BytesIO(data),read_only=data_only,data_only=data_only,keep_links=False)
    except ValueError: raise
    except Exception: raise ValueError('Unreadable Excel workbook. Save it as .xlsx and try again.')

def detect(data, sheet=None):
    b=checked_workbook(data)
    try:
        w=b[sheet] if sheet in b.sheetnames else b.active
        if w.max_column>MAX_COLS or w.max_row>MAX_ROWS+100: raise ValueError('Worksheet exceeds 5,000 rows or 150 columns.')
        best=(-1,1,{},[])
        for i, row in enumerate(w.iter_rows(max_row=min(w.max_row or 1,100),max_col=min(w.max_column or 1,MAX_COLS),values_only=True),1):
            labels=[clean(v) for v in row]
            m={k:j for k,a in ALIASES.items() for j,v in enumerate(labels,1) if norm(v) in a}
            score=sum(5 for k in REQUIRED if k in m)+len(m)
            if score>best[0]: best=(score,i,m,labels)
        _,header,m,labels=best
        # Only assume historical letters if a recognizable report header exists.
        if len(set(REQUIRED)&set(m))>=2:
            for k,j in DEFAULTS.items():
                if k not in m and j<=len(labels) and not labels[j-1]: m[k]=j
        return {'sheets':b.sheetnames,'sheet':w.title,'header':header,'mapping':m,
          'columns':[{'number':j,'label':f'{get_column_letter(j)} — {v or "(blank header)"}'} for j,v in enumerate(labels,1)],
          'fields':{k:v[0] for k,v in FIELDS.items()}}
    finally: b.close()

YES={'yes','y','true','1','sent','complete','completed','confirmed','done','issued','received'}
NO={'no','n','false','0','not sent','not complete','not completed','pending','not received','none'}
def flag(v):
    s=status(v)
    if not s:return None
    if s in YES:return True
    if s in NO:return False
    raise ValueError('Unrecognized yes/no tracking value')

def classify(r):
    sel=status(r['selection']); sig=status(r['signing']); overall=status(r['status'])
    mtm={'month to month','mtm','confirmed month to month','month to month tenancy'}
    no_sel={'','none','pending','not selected','no selection','no','awaiting selection','no response'}
    lease_sel={'12 month','12 months','12 month lease','12 mo','annual','renew','renewed','selected','yes','fixed term','renewal','12 month renewal'}
    signed={'signed','fully signed','complete','completed','all signed','executed','fully executed','lease fully signed'}
    partial={'partial','partially signed','partial signature','partially completed','resident signature incomplete','awaiting cosigner','awaiting co signer'}
    unsigned={'unsigned','not signed','pending signature','pending signatures','awaiting resident signature','awaiting signature','awaiting signatures','sent unsigned','sent','not started','incomplete','pending','lease sent'}
    pending={'pending','renewal pending','renewal still pending','incomplete','renewal incomplete','awaiting signatures','awaiting signature','awaiting resident signature','pending signature','pending signatures','partially signed','resident signature incomplete','lease sent but not signed','lease sent through docusign but not signed','renewal proposal sent but no selection received','renewal option selected but lease not sent'}
    excluded={'vacant','moved out','move out','cancelled','canceled','cancelled renewal','canceled renewal','non residential'}
    vac={'notice to vacate','ntv','not renewing','do not renew','not renewing notice to vacate'}
    known=excluded|vac|signed|partial|unsigned|pending|mtm|{'current','active','resident','tenant','occupied','renewal completed','proposal sent','no selection','selected','lease not sent',''}
    try:
        p=flag(r['proposal']); s=flag(r['sent']); c=flag(r['completed']); n=flag(r['vacate'])
    except ValueError as e: return 'Manual review',str(e)
    if (p is False and r['proposal_date']) or (s is False and r['sent_date']): return 'Manual review','Sent flag contradicts sent date'
    p=p is True or bool(r['proposal_date']); s=s is True or bool(r['sent_date'])
    if overall not in known or (sig and sig not in signed|partial|unsigned|{'not sent','not applicable','n a'}) or (sel not in mtm|no_sel|lease_sel|vac):
        return 'Manual review','Unrecognized renewal, selection or signing status'
    if overall in excluded:return 'Excluded','Moved out, vacant or cancelled'
    if n or sel in vac or overall in vac:return 'Notice to vacate','Confirmed notice to vacate'
    if sel in mtm or overall in mtm:
        if sig in partial|unsigned and s: return 'Manual review','Month-to-month selection conflicts with outstanding lease signatures'
        return 'Confirmed month-to-month','Confirmed month-to-month'
    if (c is True or sig in signed or overall in signed|{'renewal completed'}) and (sig in partial|unsigned or overall in partial or c is False and (sig in signed or overall in signed|{'renewal completed'}) or r['sent'] and flag(r['sent']) is False):
        return 'Manual review','Completion and signing status conflict'
    if c is True or sig in signed or overall in signed|{'renewal completed'}:
        return 'Completed','Renewal fully signed or completed'
    if r['signed_date'] and sig not in signed|partial: return 'Manual review','Signed date without confirmed full or partial signing status'
    if sig in partial or overall in partial:
        if not s:return 'Manual review','Partial signature without confirmed lease sent'
        return 'Partially signed','One or more signatures outstanding'
    if s:
        if sig in unsigned or overall in pending|unsigned:return 'Sent, unsigned','Lease sent; signature outstanding'
        return 'Manual review','Lease sent but signing status missing or conflicting'
    if sig in unsigned and status(r['sent']) in NO and sig not in {'not started','pending'}:return 'Manual review','Signing status conflicts with lease not sent'
    if sel in lease_sel or r['selection_date']:
        if sel in no_sel:return 'Manual review','Selection date without known selection'
        if status(r['sent']) in NO or sig in {'not sent','not started'}:return 'Selected, lease not sent','Selection received; lease not sent'
        return 'Manual review','Selection received; lease sent status unknown'
    if status(r['proposal']) in NO and not s and not p:return 'Manual review','Proposal explicitly not sent; verify before issuing a reminder'
    if p and sel in no_sel and status(r['sent']) in NO|{''}:return 'No selection','Proposal sent; selection not received'
    if overall in {'lease sent but not signed','lease sent through docusign but not signed','awaiting signatures','awaiting signature','awaiting resident signature','pending signature','pending signatures','resident signature incomplete'} and status(r['sent']) not in NO:return 'Sent, unsigned','Explicit outstanding-signature status'
    if overall=='renewal proposal sent but no selection received':return 'No selection','Explicit no-selection status'
    if overall=='renewal option selected but lease not sent':return 'Selected, lease not sent','Explicit selected/not sent status'
    if overall in pending:return 'Pending','Explicit pending renewal status'
    return 'Manual review','Insufficient renewal tracking information'

def unit_parts(v):
    m=re.fullmatch(r'(\d{3})(?:\s*[-–—/#]\s*|\s+)(?:apt\.?\s*#?\s*)?([A-Za-z0-9]+)',clean(v),re.I)
    if not m: raise ValueError('Missing or invalid unit number')
    return m.group(1),m.group(2).upper()

def verified_address(value,building,apt):
    value=' '.join(clean(value).split())
    if not value:return ''
    if not re.match(r'^'+re.escape(building)+r'\s+',value) or not re.search(r'\b(?:apt\.?|unit|#)\s*'+re.escape(apt)+r'\b',value,re.I) or not re.search(r'\bEssex\s*,?\s*MD\s+21221\b',value,re.I):
        raise ValueError('Complete verified address must match building, apartment and Essex, MD 21221')
    return value

def analyze(data,sheet,header,mapping):
    b=checked_workbook(data)
    try:
        if sheet not in b.sheetnames:raise ValueError('Select a worksheet.')
        w=b[sheet]
        if (w.max_row or 0)>MAX_ROWS+100 or (w.max_column or 0)>MAX_COLS:raise ValueError('Worksheet exceeds size limits.')
        if not isinstance(header,int) or not 1<=header<=min(100,w.max_row or 1):raise ValueError('Select a valid header row.')
        if any(k not in mapping or not mapping[k] for k in REQUIRED):raise ValueError('Map Unit, Tenant Name, Lease Expiration and Current Rent.')
        mapping={k:int(v) for k,v in mapping.items() if k in FIELDS and v}
        if any(v<1 or v>(w.max_column or 0) for v in mapping.values()) or len(set(mapping.values()))!=len(mapping):raise ValueError('Map each field to a distinct existing column.')
        records=[]
        for i,cells in enumerate(w.iter_rows(min_row=header+1,max_col=max(mapping.values()),values_only=True),header+1):
            if not any(clean(v) for v in cells): continue
            r={k:clean(cells[mapping[k]-1]) if k in mapping else '' for k in FIELDS}
            if not any(r.values()):continue
            labels=[status(v) for v in cells[:3]]
            if any(re.fullmatch(r'(grand |sub ?)?totals?|summary',v) for v in labels) or norm(r['unit']) in ALIASES['unit']:continue
            if status(r['name']) in {'vacant','vacant unit','vacancy','model','office','maintenance','non residential'} or status(r['status']) in {'vacant','non residential','office','model'}:continue
            r.update(row=i,source_rows=[i],errors=[],warnings=[],eligible=False,duplicate=False)
            if not r['name']:r['errors'].append('Missing tenant name')
            if len(r['name'])>160:r['errors'].append('Resident name too long; review household')
            try:
                building,apt=unit_parts(r['unit'] or (r['building']+'-'+r['apt']))
                r['unit']=building+'-'+apt;r['building']=building;r['apt']=apt
                try:
                    _,_,rep=renewal_fields(r['unit'],'Resident',1000,'2000-01-01')
                    suggested=rep['807 Brunswick Rd. Apt 1A Essex, MD 21221']
                except ValueError:suggested=''
                if r['address']:
                    r['address']=verified_address(r['address'],building,apt)
                    if suggested and norm(suggested)!=norm(r['address']):r['warnings'].append('Verified spreadsheet address differs from default mapping')
                else:
                    r['address']=suggested
                    if not suggested:raise ValueError('Unknown building; enter verified complete address')
            except ValueError as e:r['errors'].append(str(e))
            for key in ('expiration','effective','proposal_date','selection_date','sent_date','signed_date','last','generated','followup'):
                try:r[key]=parse_date(r[key])
                except ValueError:r['errors'].append('Invalid '+FIELDS[key][0])
            if not r['expiration']:r['errors'].append('Missing lease expiration')
            try:
                a=money(r['rent']); approved=money(r['approved']); mtm=money(r['mtm'])
                if a is None:raise ValueError('Missing current rent')
                computed=(a*Decimal('1.01')/5).quantize(Decimal('1'),rounding=ROUND_HALF_UP)*5
                # For mapped units use the original renewal generator's calculation.
                try:
                    _,_,rep=renewal_fields(r['unit'],'Resident',a,'2000-01-01')
                    computed=money(rep['1,050.00'])
                except ValueError:pass
                new=approved if approved is not None else computed
                mtm=mtm if mtm is not None else new+200
                r.update(rent=currency(a),proposed=currency(new),mtm=currency(mtm),approved=currency(approved),mtm_difference=str(mtm-new))
                if mtm-new!=200:r['warnings'].append('Approved rent difference is not $200; notice uses proposal terms without stating a difference.')
            except (ValueError,InvalidOperation):r['errors'].append('Missing or invalid current/approved rent')
            try:
                count=Decimal(r['count'] or '0')
                if not count.is_finite() or count<0 or count!=int(count) or count>100000:raise ValueError()
                r['count']=int(count)
            except (ValueError,InvalidOperation,OverflowError):r['count']=0;r['errors'].append('Invalid reminder count')
            cat,reason=classify(r)
            r['category']=cat if not r['errors'] or cat in {'Completed','Notice to vacate','Confirmed month-to-month','Excluded'} else 'Manual review';r['reason']='; '.join(r['errors']) if r['errors'] else reason
            r['eligible']=r['category'] in ELIGIBLE
            records.append(r)
        if not records:raise ValueError('No resident records found below the selected header.')
        groups=defaultdict(list)
        for r in records:
            if r['unit']:groups[r['unit']].append(r)
        for group in groups.values():
            if len(group)<2:continue
            primary=group[0]
            # Exact duplicate rows, or explicitly confirmed common agreement ID only.
            compare=('name','expiration','effective','selection','sent','signing','completed','vacate','status','rent','approved','mtm','address')
            exact=all(all(r[k]==primary[k] for k in compare) for r in group)
            agreement=primary['agreement'] and all(r['agreement']==primary['agreement'] for r in group)
            if exact or agreement:
                primary['source_rows']=[r['row'] for r in group]
                if not exact:
                    primary['name']=' & '.join(dict.fromkeys(r['name'] for r in group))
                    if any(r['category']!=primary['category'] for r in group) or any(r[k]!=primary[k] for r in group for k in ('expiration','effective','address','rent','approved','mtm')) or any(r['errors'] for r in group):
                        primary['category']='Manual review';primary['eligible']=False;primary['reason']='Co-leaseholder statuses or agreement details differ; verify all signatures and dates.'
                    elif primary['category']=='Completed' and not all(r['category']=='Completed' for r in group):
                        primary['category']='Manual review';primary['eligible']=False
                primary['count']=max(r['count'] for r in group)
                primary['last']=max(r['last'] for r in group)
                for r in group[1:]:r.update(category='Excluded',reason='Duplicate household; consolidated into row '+str(primary['row']),eligible=False,duplicate=True)
            else:
                for r in group:r.update(category='Manual review',reason='Multiple records for unit; confirm shared lease ID or select only the correct household.',eligible=False)
        return records,mapping
    finally:b.close()

def summary(records):
    c=Counter(r['category'] for r in records)
    return {'Total residents':sum(1 for r in records if not r['duplicate']),'Total completed':c['Completed'],'Total pending':sum(c[k] for k in ELIGIBLE),**{k:c[k] for k in CATEGORIES},'Eligible notices':sum(r['eligible'] for r in records)}
