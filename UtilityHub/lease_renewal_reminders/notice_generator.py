"""Use the approved Word master and original images; native PDF needs no office installation."""
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED
import re
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, Inches
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from .excel_parser import verified_address

ROOT=Path(__file__).parent
TEMPLATE=ROOT/'templates'/'renewal_reminder.docx'
DEFAULT_CONTACT={'phone':'(410) 686-5952','email':'essexvillagemarlyngardens@storkpm.com','manager_email':'freddy@storkpm.com'}
TITLE='LEASE RENEWAL REMINDER'
INTRO='Your lease renewal proposal has already been sent. Please review your renewal options and complete the following steps as soon as possible:'
SELECTED=('If you have already selected your renewal option: ','Please search your email for a message from DocuSign, including your spam or junk folder. Open the email to review and electronically sign your new lease.')
UNSELECTED=('If you have not yet selected a renewal option: ','Please contact the management office to confirm your selection and complete your renewal.')
PERSONAL={
 'No selection':'Your lease renewal proposal has already been sent. Our records indicate that we have not yet received your renewal selection. Please contact the management office as soon as possible to confirm your preferred renewal option.',
 'Selected, lease not sent':'We have received your renewal selection. Please contact the management office if you have not received your new lease agreement or require assistance completing the renewal process.',
 'Sent, unsigned':'Your lease renewal agreement has been sent through DocuSign. Our records indicate that your lease has not yet been signed. Please search your email, including your spam or junk folder, for the DocuSign email and complete your electronic signature.',
 'Partially signed':'Your lease renewal agreement has been sent through DocuSign. Our records indicate that one or more required signatures remain outstanding. Please ensure that all required leaseholders complete their electronic signatures before the applicable renewal effective date.'
}
def settings(data):
    try: issue=date.fromisoformat(data['issue']); effective=date.fromisoformat(data['effective'])
    except (KeyError,ValueError,TypeError):raise ValueError('Enter valid notice issue and renewal effective dates.')
    contacts={k:str(data.get(k,v)).strip() for k,v in DEFAULT_CONTACT.items()}
    if any(not v or len(v)>100 or any(c in v for c in '\r\n') for v in contacts.values()):raise ValueError('Enter valid contact details.')
    if not all(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',contacts[k]) for k in ('email','manager_email')):raise ValueError('Enter valid contact email addresses.')
    return dict(issue=issue.isoformat(),effective=effective.isoformat(),personalized=bool(data.get('personalized')),resident_dates=bool(data.get('resident_dates')),**contacts)

def effective_for(r,s):return r['effective'] if s['resident_dates'] and r['effective'] else s['effective']
def date_warning(r,s):
    eff=effective_for(r,s)
    warnings=list(r['warnings'])
    try:
        if r['effective'] and r['effective']!=eff:warnings.append('Batch date differs from approved resident date.')
        if r['expiration'] and date.fromisoformat(eff)!=date.fromisoformat(r['expiration'])+timedelta(days=1):warnings.append('Effective date is not the day after recorded lease expiration; verify proposal.')
    except ValueError:warnings.append('Invalid date; verify manually.')
    return warnings

def validate_record(r):
    if not r['name'] or len(r['name'])>160:raise ValueError('Missing or excessively long resident name.')
    if not r['building'] or not r['apt']:raise ValueError('Missing or invalid unit.')
    if not verified_address(r['address'],r['building'],r['apt']):raise ValueError('Enter verified complete resident address.')
    if len(r['address'])>180:raise ValueError('Address too long for top third.')
    if not r.get('proposed') or not r.get('mtm'):raise ValueError('Missing or invalid rent; correct spreadsheet.')
    if any(e.startswith('Invalid ') and 'rent' not in e.lower() for e in r.get('errors',[])):raise ValueError('Correct invalid date or tracking values in the workbook.')
    if not r.get('expiration'):raise ValueError('Missing lease expiration.')
    if r['duplicate'] or r['category'] in {'Completed','Confirmed month-to-month','Notice to vacate','Excluded'}:raise ValueError('Completed or excluded household cannot receive an automated reminder.')

def content(r,s):
    """Paragraphs with explicit bold spans. Dates retain the approved proposal reference."""
    blocks=[]
    def add(t,bold=False):blocks.append([(t,bold)])
    add('Dear Resident,')
    if s['personalized'] and r['category'] in PERSONAL:add(PERSONAL[r['category']])
    else:
        add(INTRO);blocks.append([(SELECTED[0],True),(SELECTED[1],False)]);blocks.append([(UNSELECTED[0],True),(UNSELECTED[1],False)])
    mtm='If your renewal is not completed by the effective date stated in your proposal, your tenancy will transition to month-to-month, with the month-to-month rent outlined in your renewal proposal'
    if r.get('mtm_difference') and Decimal(r['mtm_difference'])==200:mtm+=' ($200 above your proposed 12-month rent)'
    add(mtm+', subject to your lease terms and applicable notice requirements.',True)
    if s['personalized'] and r['category'] in {'No selection','Selected, lease not sent'}:add(f'If you have questions about your lease renewal, please call {s["phone"]}.')
    else:add(f'If you need your DocuSign email resent or have questions, please call {s["phone"]}.')
    add(f'If you need in-person assistance with your lease renewal, please schedule an appointment before coming to the office by emailing {s["email"]} or {s["manager_email"]}.')
    add('Thank you for your prompt attention to this matter.')
    add('Sincerely,\nEssex Village & Marlyn Gardens Management Team\nStork Property Management')
    return blocks

def address_lines(r):
    a=re.sub(r'\s*,?\s*Essex\s*,?\s*MD\s+21221\s*$', '',r['address'],flags=re.I).strip(' ,')
    return a,'Essex, MD 21221'
def formatted_day(d):
    d=date.fromisoformat(d);return f'{d:%B} {d.day}, {d.year}'

def docx_bytes(rows,s):
    if not TEMPLATE.exists():raise ValueError('Approved reminder template is missing.')
    d=Document(TEMPLATE)
    for el in list(d._element.body):
        if el.tag!=qn('w:sectPr'):d._element.body.remove(el)
    # Template header/footer and margins remain intact; body is reflowed to fit
    # address above title and exactly one notice per page.
    section=d.sections[0];section.top_margin=Inches(2.20)
    section.bottom_margin=Inches(1.05)
    def para(spans,after=4,size=12,align=None,before=0,page=False):
        p=d.add_paragraph()
        f=p.paragraph_format;f.space_before=Pt(before);f.space_after=Pt(after);f.line_spacing=Pt(14 if size==12 else size+2)
        f.keep_with_next=False;f.keep_together=True;f.widow_control=False;f.page_break_before=page
        if align is not None:p.alignment=align
        for t,b in spans:
            run=p.add_run(t);run.bold=b;run.font.size=Pt(size);run.font.name='Calibri'
        return p
    for i,r in enumerate(rows):
        validate_record(r)
        line,city=address_lines(r)
        para([(r['name'],True),('\n'+line+'\n'+city,False)],after=7,page=i>0)
        para([(TITLE,True)],after=4,size=16,align=WD_ALIGN_PARAGRAPH.CENTER)
        para([('Date: '+formatted_day(s['issue']),False)],after=7)
        for block in content(r,s):para(block,after=8)
    out=BytesIO();d.save(out);return out.getvalue()

def pdf_fonts():
    for name,file in [('Reminder','Carlito-Regular.ttf'),('Reminder-Bold','Carlito-Bold.ttf')]:
        path=ROOT/'assets'/file
        if not path.exists():return 'Helvetica','Helvetica-Bold'
        if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,str(path)))
    pdfmetrics.registerFontFamily('Reminder',normal='Reminder',bold='Reminder-Bold',italic='Reminder',boldItalic='Reminder-Bold')
    return 'Reminder','Reminder-Bold'

def pdf_bytes(rows,s):
    out=BytesIO();c=canvas.Canvas(out,pagesize=(612,792),pageCompression=1)
    regular,bold=pdf_fonts()
    for r in rows:
        validate_record(r)
        for logo in ('essex','stork','housing'):
            if not (ROOT/'assets'/f'{logo}.png').exists():raise ValueError('Missing original logo: '+logo)
        c.drawImage(str(ROOT/'assets'/'essex.png'),(612-147.6)/2,792-18-136,147.6,136,mask='auto')
        c.drawImage(str(ROOT/'assets'/'stork.png'),61.2,25.2,180,47.2,mask='auto')
        c.drawImage(str(ROOT/'assets'/'housing.png'),612-61.2-46.8,25.2,46.8,42.1,mask='auto')
        y=792-2.20*72;left=61.2;width=489.6
        def draw(spans,after=5,size=12,center=False):
            nonlocal y
            markup=''.join(('<b>'+escape(t).replace('\n','<br/>')+'</b>') if b else escape(t).replace('\n','<br/>') for t,b in spans)
            style=ParagraphStyle('reminder',fontName=regular,fontSize=size,leading=14 if size==12 else size+2,alignment=TA_CENTER if center else TA_LEFT,textColor='black',splitLongWords=1)
            p=Paragraph(markup,style);_,height=p.wrap(width,792)
            if y-height<78:raise ValueError(f"Row {r['row']}: notice exceeds one page. Shorten verified name/address or contact fields.")
            p.drawOn(c,left,y-height);y-=height+after
        line,city=address_lines(r)
        draw([(r['name'],True),('\n'+line+'\n'+city,False)],after=7)
        if y<792-264:raise ValueError(f"Row {r['row']}: address exceeds top-third fold area.")
        draw([(TITLE,True)],after=4,size=16,center=True)
        draw([('Date: '+formatted_day(s['issue']),False)],after=7)
        for b in content(r,s):draw(b,after=8)
        c.showPage()
    c.save();return out.getvalue()

def filename(r,ext):
    name=r['name'].split();short=name[0][0]+'.'+name[-1]
    short=re.sub(r'[^\w. -]','_',short)[:75]
    unit=re.sub(r'[^\w-]','_',r['unit'])
    return f"{r['row']} {short} {unit} Stork Property Management Lease Renewal Reminder.{ext}"

def output(rows,s,fmt):
    if not rows:raise ValueError('Select at least one resident.')
    stem='EVMG_Lease_Renewal_Reminders_'+s['issue']
    if fmt=='pdf':return pdf_bytes(rows,s),stem+'.pdf','application/pdf'
    if fmt=='docx':
        # Also verify geometry with PDF before making the editable version.
        pdf_bytes(rows,s)
        return docx_bytes(rows,s),stem+'.docx','application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    if fmt not in {'zip-pdf','zip-docx'}:raise ValueError('Choose an output format.')
    ext=fmt.split('-')[1];out=BytesIO()
    with ZipFile(out,'w',ZIP_DEFLATED) as z:
        for r in rows:
            rendered=pdf_bytes([r],s)
            z.writestr(filename(r,ext),rendered if ext=='pdf' else docx_bytes([r],s))
    return out.getvalue(),stem+'.zip','application/zip'
