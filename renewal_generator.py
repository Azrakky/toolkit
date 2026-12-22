from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from io import BytesIO
import re, zipfile
from docx import Document
from openpyxl import load_workbook

TEMPLATE = Path(__file__).with_name('renewal-template.docx')

def generate(data, effective, combined=False):
    from copy import deepcopy
    from docx.text.paragraph import Paragraph
    from docx.oxml.ns import qn
    if combined:
        d = Document(TEMPLATE)
        body = d._element.body
        original = [deepcopy(el) for el in body if el.tag != qn("w:sectPr")]
        for el in list(body):
            if el.tag != qn("w:sectPr"): body.remove(el)
    day = date.fromisoformat(effective)
    formatted = f'{day:%B} {day.day}, {day.year}'
    book = load_workbook(BytesIO(data), read_only=True, data_only=True)
    out = BytesIO(); count = 0; errors = []
    try:
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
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
                    unit, name, replacements = renewal_fields(unit, name, rent, effective)
                except Exception as exc:
                    errors.append(f'Row {row}: {exc}'); continue
                if combined:
                    if count: d.add_page_break()
                    added = [deepcopy(el) for el in original]
                    for el in added: body.insert_element_before(el, "w:sectPr")
                    paragraphs = [Paragraph(el, d._body) for el in added if el.tag == qn("w:p")]
                else:
                    d=Document(TEMPLATE)
                    paragraphs=d.paragraphs
                fill_paragraphs(paragraphs, replacements)
                if not combined:
                    b=BytesIO(); d.save(b)
                    short=re.sub(r'[^\w. -]','_',name[0]+'.'+name.split()[-1])
                    z.writestr(f'{row} {short} {unit} Stork Property Management Renewal Response EVMG.docx',b.getvalue())
                count+=1
            if not header_found: raise ValueError('Could not locate the report header (B: Unit, C: Tenant, H: Rent).')
            if not count: raise ValueError('No valid resident rows found. '+ '; '.join(errors[:12]))
            if errors: z.writestr('REVIEW_SKIPPED_ROWS.txt', 'These rows did not generate notices. Correct them and rerun as needed.\n'+'\n'.join(errors))
    finally: book.close()
    if combined:
        if errors: raise ValueError(f"{len(errors)} invalid rows skipped. Download the ZIP and review REVIEW_SKIPPED_ROWS.txt before generating the combined Word document.")
        result=BytesIO(); d.save(result)
        return result.getvalue(),count,0
    return out.getvalue(),count,len(errors)

def generate_combined(data, effective):
    return generate(data, effective, combined=True)


def renewal_fields(unit, name, rent, effective):
    day = date.fromisoformat(effective)
    formatted = f'{day:%B} {day.day}, {day.year}'
    m = re.fullmatch(r'(\d{3})(?:\s*[-–—/#]\s*|\s+)(?:apt\.?\s*#?\s*)?([A-Za-z0-9]+)',str(unit).strip(),re.I)
    if not m: raise ValueError(f'Invalid unit {unit!r}')
    building, apt = m.groups(); apt=apt.upper(); unit=f'{building}-{apt}'
    street = {'2':'S. Marlyn Ave.','9':'Garden Dr.','8':'Brunswick Rd.','5':'S. Marlyn Ave.','4':'S. Marlyn Ave.'}.get(building[0])
    if not street: raise ValueError('Unknown building')
    if not name or not str(name).strip(): raise ValueError('Missing tenant name')
    name=str(name).strip().title()
    amount=Decimal(str(rent).replace('$','').replace(',','').strip())
    if not amount.is_finite() or amount<=0: raise ValueError('Invalid rent')
    new=(amount*Decimal('1.01')/5).quantize(Decimal('1'),rounding=ROUND_HALF_UP)*5

    replacements={'807 Brunswick Rd. Apt 1A Essex, MD 21221':f'{building} {street} Apt {apt} Essex, MD 21221','807-1A':unit,'Daniel Blanco':name,'1,050.00':f'{new:,.2f}','1,250.00':f'{new+200:,.2f}','January 1, 2027':formatted}
    return unit, name, replacements

def fill_paragraphs(paragraphs, replacements):
    for p in paragraphs:
        for r in p.runs:
            if r.text in replacements: r.text=replacements[r.text]

def generate_single(unit, name, rent, effective):
    unit, name, replacements = renewal_fields(unit, name, rent, effective)
    d = Document(TEMPLATE)
    fill_paragraphs(d.paragraphs, replacements)
    out = BytesIO()
    d.save(out)
    return out.getvalue(), f"Lease_Renewal_{unit}.docx"
