from copy import copy
from io import BytesIO
from .excel_parser import checked_workbook, FIELDS

TRACK_FIELDS=('reminder_effective','generated','last','count','method','notes','followup')
def export_tracker(data,sheet,header,mapping,changes):
    b=checked_workbook(data,data_only=False)
    try:
        w=b[sheet]
        m=dict(mapping)
        for field in TRACK_FIELDS:
            if field not in m:
                col=w.max_column+1
                cell=w.cell(header,col,FIELDS[field][0])
                if col>1:cell._style=copy(w.cell(header,col-1)._style)
                m[field]=col
        for row,values in changes.items():
            for k,v in values.items():
                if k not in TRACK_FIELDS:continue
                cell=w.cell(int(row),m[k])
                cell.value=v
                # Values entered by operators are literal, never executable Excel formulas.
                if isinstance(v,str):cell.data_type='s'
        out=BytesIO();b.save(out);return out.getvalue()
    finally:b.close()
