"""Original DC-CV-115 PDF overlay and notice batch processing."""
from pathlib import Path
from io import BytesIO
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import re, zipfile, json, os, base64
import fitz
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Font, PatternFill, Alignment

TEMPLATE = Path(__file__).with_name('dc-cv-115-template.pdf')
D = lambda v: Decimal(str(v or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

def money(n): return f'{n:,.2f}'
def text(v): return str(v).strip() if v is not None else ''
def safe(v): return re.sub(r'[^A-Za-z0-9_-]+','_',text(v))[:65].strip('_') or 'Unknown'

def address(unit):
    m=re.match(r'^(\d{3})\s*[- ]\s*(.+)$',text(unit))
    if not m: return None
    b=int(m.group(1));apt=m.group(2).strip()
    street=('S. Marlyn Ave.' if 200<=b<=299 or 400<=b<=599 else 'Brunswick Rd.' if 800<=b<=899 else 'Garden Dr.' if 900<=b<=999 else None)
    return f'{b} {street} #{apt}' if street else None

def put(page, value, x,y, width, maxsize=9):
    value=text(value)
    if not value:return
    size=maxsize
    while fitz.get_text_length(value,fontname='helv',fontsize=size)>width and size>5.5:size-=.25
    if fitz.get_text_length(value,fontname='helv',fontsize=size)>width:raise ValueError('Text too long for original form field: '+value[:45])
    page.insert_text((x,y),value,fontname='helv',fontsize=size,color=(0.04,.13,.26),overlay=True)

def stamp(r, notice_date, fee, total, rent_claim, first_month, last_month, service, signature=None):
    doc=fitz.open(TEMPLATE);p=doc[0]
    put(p,'Freddy Cribas Hernandez',69,61,480)
    put(p,'846 Brunswick Rd.',50,83,500)
    put(p,'Essex, MD 21221',50,106,240)
    put(p,'(410) 686-5952',311,106,239)
    put(p,'freddy@storkpm.com',50,130,500)
    put(p,r['name'],51,153,240)
    put(p,r['address'],51,197,499)
    put(p,'Essex, MD 21221',51,218,240)
    put(p,r['phone'],311,218,239)
    put(p,r['email'],51,239,499)
    # Amounts align to the blank spaces after $ and before printed labels
    put(p,money(rent_claim),40,310,83)
    put(p,money(fee),40,330,83)
    put(p,money(total),40,355,83)
    # Mark the original months checkboxes (no new checkbox graphics)
    p.insert_text((182,309),'X',fontsize=9,fontname='helv')
    p.insert_text((207,329),'X',fontsize=9,fontname='helv')
    put(p,first_month,314,310,90,8)
    put(p,last_month,431,310,110,8)
    put(p,first_month,314,330,90,8)
    put(p,last_month,431,330,110,8)
    put(p,notice_date.strftime('%m/%d/%Y'),304,474,180)
    if service == 'posted':
        # Original checkbox preceding 'Affixed to the door' at x~493
        p.insert_text((319,493),'X',fontsize=9,fontname='helv')
    if signature:
        # Exact approved signature region, including unchanged printed line/label.
        p.insert_image(fitz.Rect(318,532,354,562),stream=signature,keep_proportion=False,overlay=True)
        # Flatten signed page so the signature is not a separate PDF image.
        pix=p.get_pixmap(matrix=fitz.Matrix(4,4),alpha=False)
        flat=fitz.open(); fp=flat.new_page(width=p.rect.width,height=p.rect.height)
        fp.insert_image(fp.rect,pixmap=pix)
        b=flat.tobytes(garbage=4,deflate=True);flat.close();doc.close();return b
    # Signature date remains blank for manual completion.
    b=doc.tobytes(garbage=4,deflate=True);doc.close();return b

def generate(excel_bytes, report_month, notice_date, fee_rate, fee_included, service, sign=False):
    signature=None
    if sign:
        if os.environ.get("RAILWAY_ENVIRONMENT") and (not os.environ.get("UTILITYHUB_USERNAME") or len(os.environ.get("UTILITYHUB_PASSWORD", "")) < 16 or ":" in os.environ.get("UTILITYHUB_USERNAME", "")):
            raise ValueError("Signing requires configured UtilityHub login credentials.")
        encoded=os.environ.get("NOTICE_SIGNATURE_BASE64")
        path=Path(__file__).with_name("notice-signature.private.png")
        if not encoded and not path.is_file(): raise ValueError("Private signature not configured on server.")
        signature=base64.b64decode(encoded,validate=True) if encoded else path.read_bytes()
    report=datetime.strptime(report_month+'-01','%Y-%m-%d')
    nd=datetime.strptime(notice_date,'%Y-%m-%d')
    wb=load_workbook(BytesIO(excel_bytes),read_only=True,data_only=True)
    ws=wb.active
    rows=[];warnings=[];reviewed=0;missing_phone=0;missing_email=0
    for index,values in enumerate(ws.iter_rows(min_row=2,values_only=True),start=2):
        if len(values)<12:continue
        unit=text(values[1]);name=text(values[2]);g=values[6]
        if not unit and not name:continue
        try: balance=D(g)
        except Exception: warnings.append(f'Row {index}: invalid balance');continue
        reviewed+=1
        if balance<Decimal('400.00'):continue
        addr=address(unit)
        if not addr: warnings.append(f'Row {index}: unknown building address for {unit}; skipped pending review');continue
        phone=text(values[4]);email=text(values[15]) if len(values)>15 else ''
        missing_phone+=not bool(phone);missing_email+=not bool(email)
        amounts=[]
        for j in range(8,12):
            try:amounts.append(D(values[j] if len(values)>j else 0))
            except Exception:amounts.append(D(0));warnings.append(f'Row {index}: invalid monthly amount in column {chr(65+j)}')
        if sum(amounts)!=balance:warnings.append(f'Row {index} ({unit}): I–L sum {money(sum(amounts))} differs from G {money(balance)}')
        older=[i for i,v in enumerate(amounts) if v!=0]
        if not older:warnings.append(f'Row {index} ({unit}): months owed not identified; skipped pending review');continue
        oldest=max(older)
        start_month=(report.month-1-oldest)%12+1
        start_year=report.year+(report.month-1-oldest)//12
        first=datetime(start_year,start_month,1).strftime('%B %Y')
        last=report.strftime('%B %Y')
        current=amounts[0]
        # Charge 5% on current-month rent, never on already-accrued total balance.
        fee=(current*fee_rate/100).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        rent_claim=balance-fee if fee_included else balance
        total=balance if fee_included else balance+fee
        if rent_claim<0:warnings.append(f'Row {index} ({unit}): fee exceeds balance; skipped');continue
        rows.append(dict(name=name,unit=unit,address=addr,phone=phone,email=email,current=current,balance=balance,fee=fee,total=total,rent_claim=rent_claim,first=first,last=last,period=first+' – '+last,index=index))
    if not rows:raise ValueError('No eligible, valid notices to generate. Check the report and address/month review warnings.')
    out=BytesIO();combined=fitz.open();track=Workbook();sheet=track.active;sheet.title='Notice Tracking'
    sheet.append(['Tenant Name','Apartment Number','Complete Property Address','Telephone','Email','Current-Month Balance','Months Owed','Total Outstanding Balance','5% Late Fee','Notice Total','Review Notes'])
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for r in rows:
            b=stamp(r,nd,r['fee'],r['total'],r['rent_claim'],r['first'],r['last'],service,signature)
            filename=f"10-Day_Notice_{safe(r['unit'])}_{safe(r['name'])}.pdf"
            z.writestr('Individual_Notices/'+filename,b)
            one=fitz.open(stream=b,filetype='pdf');combined.insert_pdf(one);one.close()
            notes='; '.join(w for w in warnings if f"Row {r['index']} " in w or f"Row {r['index']}:" in w)
            sheet.append([r['name'],r['unit'],r['address']+', Essex, MD 21221',r['phone'],r['email'],float(r['current']),r['period'],float(r['balance']),float(r['fee']),float(r['total']),notes])
        stamp_date=nd.strftime('%m%d%Y')
        z.writestr(f'10-Day_Notices_Combined_{stamp_date}.pdf',combined.tobytes(garbage=4,deflate=True));combined.close()
        for cell in sheet[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='253A5B');cell.alignment=Alignment(wrap_text=True)
        for col,width in {'A':25,'B':19,'C':43,'D':20,'E':30,'F':23,'G':30,'H':26,'I':18,'J':20,'K':60}.items():sheet.column_dimensions[col].width=width
        for row in sheet.iter_rows(min_row=2):
            for i in [5,7,8,9]:row[i].number_format='$#,##0.00'
        sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
        buf=BytesIO();track.save(buf);z.writestr(f'10-Day_Notices_Tracking_{stamp_date}.xlsx',buf.getvalue())
        summary={'reviewed':reviewed,'qualified_and_generated':len(rows),'missing_phone':missing_phone,'missing_email':missing_email,'warnings':warnings,'notice_date':notice_date,'report_month':report_month,'late_fee_rate_percent':str(fee_rate),'late_fee_already_in_column_g':fee_included,'service':service,'signature_applied':bool(signature),'notice_pdf_template':'Original Maryland DC-CV-115 Rev. 10/2024; original page preserved with text overlay','assumptions':'Column G is treated as rent claimed; 5% fee calculated on Column I. Review rent ledger and lease before service.'}
        z.writestr('Batch_Summary.json',json.dumps(summary,indent=2))
    return out.getvalue(),summary
