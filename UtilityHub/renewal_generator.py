from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from io import BytesIO
import re, zipfile
from docx import Document
from openpyxl import load_workbook

TEMPLATE = Path(__file__).with_name('renewal-template.docx')

def generate(data, effective):
    day = date.fromisoformat(effective)
    formatted = f'{day:%B} {day.day}, {day.year}'
    book = load_workbook(BytesIO(data), read_only=True, data_only=True)
    out = BytesIO(); count = 0; errors = []
    try:
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
<<<<<<< HEAD
            header_found = False
            for row, cells in enumerate(book.active.iter_rows(max_col=8, values_only=True), 1):
                labels = [str(v or '').strip().lower() for v in cells]
                if labels[1] in ('unit', 'unit number', 'unit #') and labels[2] in ('tenant', 'resident', 'tenant name', 'resident name') and labels[7] in ('rent', 'current rent', 'actual rent'):
                    header_found = True
                    continue
                if not header_found: continue
                if any(re.fullmatch(r'(?:grand\s+|sub\s*)?totals?:?', label, re.I) for label in labels[:3]): continue
                unit, name, rent = cells[1], cells[2], cells[7]
                if not any(v is not None and str(v).strip() for v in (unit,name,rent)): continue
                if any(re.fullmatch(r'(?:grand\s+|sub\s*)?totals?:?', str(v or '').strip(), re.I) for v in (unit,name)): continue
                if str(unit).strip().lower() in ('unit','unit number'): continue
                try:
                    m = re.fullmatch(r'(\d{3})(?:\s*[-–—/#]\s*|\s+)(?:apt\.?\s*#?\s*)?([A-Za-z0-9]+)',str(unit).strip(),re.I)
                    if not m: raise ValueError(f'Invalid unit {unit!r}')
                    building, apt = m.groups(); apt=apt.upper(); unit=f'{building}-{apt}'
                    street = {'2':'S. Marlyn Ave.','9':'Garden Dr.','8':'Brunswick Rd.','5':'S. Marlyn Ave.','4':'S. Marlyn Ave.'}.get(building[0])
=======
            for row, cells in enumerate(book.active.iter_rows(min_row=2,max_col=8,values_only=True),2):
                unit, name, rent = cells[1], cells[2], cells[7]
                if not any(v is not None for v in (unit,name,rent)): continue
                if str(unit).strip().lower() in ('unit','unit number','total','totals','grand total'): continue
                try:
                    m = re.fullmatch(r'(\d{3})\s*-\s*([A-Za-z0-9]+)',str(unit).strip())
                    if not m: raise ValueError('Invalid unit')
                    building, apt = m.groups(); apt=apt.upper(); unit=f'{building}-{apt}'
                    street = {'2':'Garden Dr.','9':'Garden Dr.','8':'Brunswick Rd.','5':'Brunswick Rd.','4':'Brunswick Rd.'}.get(building[0])
>>>>>>> 00e027082216d58e7a477f4f01147eab3251ea35
                    if not street: raise ValueError('Unknown building')
                    if not name or not str(name).strip(): raise ValueError('Missing tenant name')
                    name=str(name).strip().title()
                    amount=Decimal(str(rent).replace('$','').replace(',','').strip())
                    if not amount.is_finite() or amount<=0: raise ValueError('Invalid rent')
                    new=(amount*Decimal('1.01')/5).quantize(Decimal('1'),rounding=ROUND_HALF_UP)*5
                except Exception as exc:
                    errors.append(f'Row {row}: {exc}'); continue
                d=Document(TEMPLATE)
                replacements={'504 Brunswick Rd. Apt 1B Essex, MD 21221':f'{building} {street} Apt {apt} Essex, MD 21221','504-1B':unit,'Devin Moody':name,'1,050.00':f'{new:,.2f}','1,250.00':f'{new+200:,.2f}','January 1, 2027':formatted}
                for p in d.paragraphs:
                    for r in p.runs:
                        if r.text in replacements: r.text=replacements[r.text]
                    if p.text.startswith('☐'):
                        pp=p._p.get_or_add_pPr(); pp.get_or_add_numPr().get_or_add_numId().val=0
                        if p.text.startswith('☐ I do NOT') and not p.text.endswith('.'): p.runs[-1].text+='.'
                b=BytesIO(); d.save(b)
                short=re.sub(r'[^\w. -]','_',name[0]+'.'+name.split()[-1])
                z.writestr(f'{row} {short} {unit} Stork Property Management Renewal Response EVMG.docx',b.getvalue()); count+=1
<<<<<<< HEAD
            if not header_found: raise ValueError('Could not locate the report header (B: Unit, C: Tenant, H: Rent).')
            if not count: raise ValueError('No valid resident rows found. '+ '; '.join(errors[:12]))
            if errors: z.writestr('REVIEW_SKIPPED_ROWS.txt', 'These rows did not generate notices. Correct them and rerun as needed.\n'+'\n'.join(errors))
    finally: book.close()
    return out.getvalue(),count,len(errors)
=======
            if errors: raise ValueError('Review workbook: '+'; '.join(errors[:12]))
            if not count: raise ValueError('No resident rows found.')
    finally: book.close()
    return out.getvalue(),count
>>>>>>> 00e027082216d58e7a477f4f01147eab3251ea35
