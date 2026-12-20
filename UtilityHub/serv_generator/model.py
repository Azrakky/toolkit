"""SERV record normalization, calculation and output text. No guessed costs."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import date
import re

COSTS = ('labor','equipment','materials','permits','disposal','taxes','other')
STATUS = ('Draft','Awaiting Estimates','Ready for Submission','Submitted','Additional Information Requested','Partially Approved','Approved','Denied','Deposit Paid','Equipment Ordered','Scheduled','In Progress','Pending Inspection','Completed','Closed','Archived')
PRIORITIES = ('Emergency','Urgent','High','Routine','Planned')
TYPES = ('Written','Verbal','Pending')
CATEGORIES = ('Boilers','HVAC','Plumbing','Electrical','Roofing','Water damage','Mold remediation','Appliances','Apartment renovations','Flooring','Structural repairs','Landscaping','Snow removal','Cleaning','Pest control','Safety','Inspections','Capital improvements','Other')
DEFAULTS = {'property':'Essex Village & Marlyn Gardens','code':'EVMG','manager':'Freddy Cribas Hernandez','regional':'James Lowder II','management':'Stork Property Management','ownership':'GLC Essex Village Marlyn Gardens LLC','office':'846 Brunswick Rd., Essex, MD 21221'}
TEXT_FIELDS = ('title','property','code','manager','regional','management','ownership','office','category','priority','status','date','issue_date','report_date','condition','cause','repairable','existing','previous','temporary','temporary_status','impact','scope','replacement','safety','notes','recommendation','risk','approval_type','conditions','approval_notes','project_notes','visual_notes','recommended','apartment_count','vendor_followup','approval_date','approved_by')
VENDOR_FIELDS = ('name','contact','phone','email','address','number','date','expiration','type','classification','quote_note','scope','exclusions','warranty','start','completion','removal','inspection','permits_note','selection_reason')
PAYMENT_FIELDS = ('milestone','date','status','reference')
def s(v, limit=10000):
    return str(v if v is not None else '').strip()[:limit]
def money(v):
    if v is None or v == '': return None
    try:
        d=Decimal(str(v).replace(',','').replace('$',''))
        if not d.is_finite() or not 0<=d<=Decimal('1000000000'): raise ValueError()
        return str(d.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
    except (ValueError,InvalidOperation): raise ValueError('Costs must be nonnegative numbers, or blank if pending.')
def fmt(v): return 'Pending' if v is None else f'${Decimal(v):,.2f}'
def address(n):
    n=s(n,200)
    if re.fullmatch(r'\d{3}',n):
        st={2:'S. Marlyn Ave.',4:'S. Marlyn Ave.',5:'S. Marlyn Ave.',8:'Brunswick Rd.',9:'Garden Dr.'}.get(int(n)//100)
        if st: return f'{n} {st}, Essex, MD 21221'
    return n
def clean(d):
    if not isinstance(d,dict): raise ValueError('Expected a SERV record.')
    out={k:s(d.get(k,DEFAULTS.get(k,''))) for k in TEXT_FIELDS}
    out['date']=out['date'] or date.today().isoformat()
    out['priority']=out['priority'] or 'Routine';out['status']=out['status'] or 'Draft'
    if out['status'] not in STATUS or out['priority'] not in PRIORITIES: raise ValueError('Invalid status or priority.')
    out['buildings']=[]
    for b in d.get('buildings',[])[:100]:
        a=s(b.get('address'),200); u=b.get('units')
        if not a: continue
        if u in ('',None): u=None
        else:
            if not str(u).isdigit() or int(u)>10000:raise ValueError('Apartment counts must be whole nonnegative numbers.')
            u=int(u)
        out['buildings'].append({'address':address(a) if out['code'].upper()=='EVMG' else a,'units':u})
    out['vendors']=[]
    for v in d.get('vendors',[])[:50]:
        if not s(v.get('name')):continue
        row={k:s(v.get(k)) for k in VENDOR_FIELDS}
        row['type']=row['type'] or 'Pending'
        if row['type'] not in TYPES:raise ValueError('Invalid estimate type.')
        row['quoted']=money(v.get('quoted'));row['costs']={k:money(v.get('costs',{}).get(k)) for k in COSTS}
        row['payments']=[]
        for p in v.get('payments',[])[:100]:
            if not s(p.get('milestone')) and p.get('amount') in ('',None):continue
            row['payments'].append({**{k:s(p.get(k)) for k in PAYMENT_FIELDS},'amount':money(p.get('amount'))})
        out['vendors'].append(row)
    out['requested']=money(d.get('requested'))
    out['approved']=money(d.get('approved'))
    out['attachments']=[{'id':s(a.get('id'),40),'caption':s(a.get('caption'),1500),'kind':s(a.get('kind'),20)} for a in d.get('attachments',[])[:100] if re.fullmatch(r'[a-f0-9]{32}',s(a.get('id')))]
    return out
def summary(d):
    vs=d['vendors']; v=next((v for v in vs if v['name']==d['recommended']),None)
    costs=v['costs'] if v else {}
    known=sum((Decimal(x) for x in costs.values() if x is not None),Decimal(0))
    total=None
    if v:
        if v['classification']=='Complete project' and v['quoted'] is not None and v['type']=='Written': total=Decimal(v['quoted']);known=max(known,total)
        elif all(costs.get(k) is not None for k in COSTS): total=known
    paid=sum((Decimal(p['amount']) for p in (v['payments'] if v else []) if p['amount'] is not None and p['status']=='Paid'),Decimal(0))
    scheduled=sum((Decimal(p['amount']) for p in (v['payments'] if v else []) if p['amount'] is not None),Decimal(0))
    warnings=[]
    for label,key in [('Project title','title'),('Scope','scope'),('Resident impact','impact'),('Recommendation','recommendation'),('Recommended vendor','recommended')]:
        if not d.get(key):warnings.append(label+' missing')
    if not d['buildings']:warnings.append('Affected building/location missing')
    if d['buildings'] and any(b['units'] is None for b in d['buildings']):warnings.append('Affected apartment count incomplete')
    if not v: warnings.append('Select a valid recommended vendor')
    else:
        if v['type']!='Written':warnings.append('Recommended vendor does not have a written estimate')
        if total is None:warnings.append('Complete project cost pending')
        for label,key in [('Completion timeline','completion'),('Warranty','warranty'),('Permit/inspection requirements','inspection'),('Removal/disposal inclusion','removal')]:
            if not v[key] or re.search(r'pending|unknown|unconfirm',v[key],re.I):warnings.append(label+' pending')
        if v['payments'] and (any(p['amount'] is None for p in v['payments']) or (v['quoted'] is not None and scheduled!=Decimal(v['quoted']))):warnings.append('Payment schedule incomplete or does not match quote')
    if d['requested'] is None:warnings.append('Immediate approval amount pending')
    if not any(a['kind']=='Photo' for a in d['attachments']):warnings.append('No photographs attached')
    return {'known':str(known),'total':str(total) if total is not None else None,'paid':str(paid),'scheduled':str(scheduled),'remaining':str(total-paid) if total is not None else None,'warnings':warnings,'units':sum(b['units'] for b in d['buildings']) if d['buildings'] and all(b['units'] is not None for b in d['buildings']) else None}
def subject(d):
    return ('URGENT ' if d['priority'] in ('Emergency','Urgent') else '')+'SERV '+d['code']+' — '+(d['title'] or 'Untitled request')
def sections(d):
    z=summary(d);vlist=[]
    for v in d['vendors']:
        lines=[v['name']+(' (Recommended)' if v['name']==d['recommended'] else '')]
        lines.append(f"{v['type']} estimate | {v['classification'] or 'Coverage pending'} | Quoted: {fmt(v['quoted'])}")
        for k,l in [('contact','Contact'),('phone','Phone'),('email','Email'),('address','Address'),('number','Estimate #'),('date','Estimate date'),('expiration','Expires'),('quote_note','Quote notes'),('scope','Scope'),('exclusions','Exclusions'),('start','Earliest start'),('completion','Completion'),('warranty','Warranty'),('removal','Removal/disposal'),('permits_note','Permits'),('inspection','Inspections'),('selection_reason','Selection notes')]:
            if v[k]:lines.append(l+': '+v[k])
        if any(x is not None for x in v['costs'].values()):
            lines.append('Cost breakdown: '+', '.join(k.title()+': '+fmt(v['costs'][k]) for k in COSTS))
        if v['payments']:
            lines.append('Payment schedule:')
            lines.extend(f"• {p['milestone']}: {fmt(p['amount'])}"+(f" ({p['date']})" if p['date'] else '')+(f" — {p['status']}" if p['status'] else '')+(f" | {p['reference']}" if p['reference'] else '') for p in v['payments'])
        vlist.append('\n'.join(lines))
    scope=[f"Location: {', '.join(b['address'] for b in d['buildings']) or 'Pending'}",f"Affected buildings: {len(d['buildings'])}; affected apartments: {z['units'] if z['units'] is not None else d['apartment_count'] or 'Pending'}"]
    for k,l in [('issue_date','Issue started'),('report_date','Reported'),('condition','Existing condition'),('cause','Cause'),('repairable','Repairable'),('existing','Existing equipment'),('previous','Previous repairs'),('temporary','Temporary solution'),('temporary_status','Temporary solution status'),('impact','Resident impact'),('scope','Proposed scope'),('replacement','Replacement equipment'),('safety','Safety considerations'),('notes','Additional notes')]:
        if d[k]:scope.append(l+': '+d[k])
    e='\n\n'.join(vlist)+f"\n\nKnown project costs: {fmt(z['known'])}\nTotal project cost: {fmt(z['total'])}\nImmediate funding requested: {fmt(d['requested'])}\n"
    r='\n'.join(x for x in [d['recommendation'], 'Recommended vendor: '+(d['recommended'] or 'Pending'), 'Risk of delay: '+d['risk'] if d['risk'] else '', 'Approval requested: '+(d['approval_type'] or 'Pending')+' — '+fmt(d['requested']), 'Approval conditions: '+d['conditions'] if d['conditions'] else ''] if x)
    vis=d['visual_notes'] or 'Supporting visual evidence to be attached where available.'
    for i,a in enumerate(d['attachments'],1):vis+=f"\n{i}. {a['kind'] or 'Attachment'} — {a['caption'] or 'See supporting file'}"
    return [('S – Scope','\n'.join(scope)),('E – Estimate',e.strip()),('R – Recommendation',r),('V – Visual',vis)]
def email(d):
    return 'Good morning,\n\nI am requesting approval for '+(d['title'] or 'the proposed work')+' at '+d['property']+'.\n\n'+'\n\n'.join(k+'\n'+v for k,v in sections(d))+'\n\nThank you,\n'+d['manager']+'\nProperty Manager\n'+d['property']
def followup(d):
    v=next((v for v in d['vendors'] if v['name']==d['recommended']),None)
    n=v['contact'] if v else ''
    return f"Hello {n or 'there'},\n\nBefore submitting {d['title'] or 'this project'} for approval, please confirm the following:\n"+'\n'.join('• '+w for w in summary(d)['warnings'] if any(x in w.lower() for x in ('cost','timeline','warranty','permit','removal','payment schedule','written estimate')))+'\n\nPlease provide a written breakdown of any excluded equipment, materials, permits, removal/disposal and additional charges, as applicable.\n\nThank you,\n'+d['manager']
