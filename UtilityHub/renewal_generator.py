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
                    if not street: raise ValueError('Unknown building')
                    if not name or not str(name).strip(): raise ValueError('Missing tenant name')
                    name=str(name).strip().title()
                    amount=Decimal(str(rent).replace('$','').replace(',','').strip())
                    if not amount.is_finite() or amount<=0: raise ValueError('Invalid rent')
                    new=(amount*Decimal('1.01')/5).quantize(Decimal('1'),rounding=ROUND_HALF_UP)*5
                except Exception as exc:
                    errors.append(f'Row {row}: {exc}'); continue
                d=Document(TEMPLATE)
                replacements={'807 Brunswick Rd. Apt 1A Essex, MD 21221':f'{building} {street} Apt {apt} Essex, MD 21221','807-1A':unit,'Daniel Blanco':name,'1,050.00':f'{new:,.2f}','1,250.00':f'{new+200:,.2f}','January 1, 2027':formatted}
                for p in d.paragraphs:
                    for r in p.runs:
                        if r.text in replacements: r.text=replacements[r.text]
                b=BytesIO(); d.save(b)
                short=re.sub(r'[^\w. -]','_',name[0]+'.'+name.split()[-1])
                z.writestr(f'{row} {short} {unit} Stork Property Management Renewal Response EVMG.docx',b.getvalue()); count+=1
            if not header_found: raise ValueError('Could not locate the report header (B: Unit, C: Tenant, H: Rent).')
            if not count: raise ValueError('No valid resident rows found. '+ '; '.join(errors[:12]))
            if errors: z.writestr('REVIEW_SKIPPED_ROWS.txt', 'These rows did not generate notices. Correct them and rerun as needed.\n'+'\n'.join(errors))
    finally: book.close()
    return out.getvalue(),count,len(errors)


def generate_pdf(data, effective):
    import shutil, subprocess, tempfile, os
    import fitz
    office = os.environ.get('LIBREOFFICE_PATH') or shutil.which('soffice') or shutil.which('libreoffice')
    if not office:
        office = next((str(p) for p in [Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'LibreOffice/program/soffice.exe', Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) / 'LibreOffice/program/soffice.exe'] if p.is_file()), None)
    if not office:
        raise ValueError('Combined PDF requires LibreOffice on the UtilityHub server. Install it or set LIBREOFFICE_PATH. ZIP downloads still work.')
    archive, count, skipped = generate(data, effective)
    if skipped:
        raise ValueError(f'{skipped} invalid rows skipped. Download the ZIP and review REVIEW_SKIPPED_ROWS.txt before generating a combined PDF.')
    with tempfile.TemporaryDirectory(prefix='renewals-') as tmp, zipfile.ZipFile(BytesIO(archive)) as z, fitz.open() as combined:
        root = Path(tmp); paths = []
        for i, name in enumerate(n for n in z.namelist() if n.endswith('.docx')):
            path = root / f'notice-{i:05d}.docx'; path.write_bytes(z.read(name)); paths.append(path)
        result = subprocess.run([office, '-env:UserInstallation='+ (root/'profile').as_uri(), '--headless', '--convert-to', 'pdf', '--outdir', str(root), *map(str, paths)], capture_output=True, timeout=300)
        if result.returncode or any(not p.with_suffix('.pdf').is_file() for p in paths):
            raise ValueError('LibreOffice could not convert all notices to PDF. Check the server installation.')
        for p in paths:
            with fitz.open(p.with_suffix('.pdf')) as doc:
                combined.insert_pdf(doc)
        return combined.tobytes(garbage=4, deflate=True), count, skipped
