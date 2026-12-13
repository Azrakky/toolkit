from pathlib import Path
from io import BytesIO
from copy import deepcopy
from docx import Document
from docx.table import _Row
from .calculations import calculate

def generate(data):
    v=calculate(data)
    d=Document(Path(__file__).parent/'templates'/'Welcome_Letter.docx')
    def replace(p,text):
        p.runs[0].text=text
        for r in p.runs[1:]: r.text=''
    def cash(n): return f'${n:,.2f}'
    def dt(n): return n.strftime('%m/%d/%Y')
    replace(d.paragraphs[12],f"Address: {v['address']} | Unit: {v['unit']} | Move-in date: {dt(v['day'])}")
    t=d.tables[0]
    for i in (1,2): replace(t.rows[i].cells[1].paragraphs[0],cash(v['rent']))
    for charge in v['charges']:
        tr=deepcopy(t.rows[2]._tr); t.rows[-1]._tr.addprevious(tr)
        row=_Row(tr,t)
        replace(row.cells[0].paragraphs[0],charge['description'])
        replace(row.cells[1].paragraphs[0],cash(charge['amount']))
    replace(t.rows[-1].cells[1].paragraphs[0],cash(v['total']))
    replace(d.paragraphs[15],f"{'Full rent' if v['day'].day==1 else 'Prorated rent'} due on {dt(v['next'])}: {cash(v['prorated'])}")
    replace(d.paragraphs[16],f"Regular monthly rent {'continues' if v['day'].day==1 else 'resumes'} on {dt(v['regular'])}: {cash(v['rent'])}")
    out=BytesIO(); d.save(out)
    return out.getvalue(),f"Welcome Letter {v['building']}-{v['unit']}_{v['day']:%m-%d-%Y}.docx"
