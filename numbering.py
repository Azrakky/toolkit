import os, sqlite3, json
from datetime import date

def issue(data, render):
    year=date.fromisoformat(data['issued']).year
    path=os.getenv('CH_INVOICE_DB','invoices.sqlite3')
    with sqlite3.connect(path, timeout=30) as db:
        db.execute('CREATE TABLE IF NOT EXISTS invoices (number TEXT PRIMARY KEY, year INTEGER, seq INTEGER, payload TEXT, UNIQUE(year,seq))')
        db.execute('BEGIN IMMEDIATE')
        number=data.get('number','').strip()
        if number:
            row=db.execute('SELECT year FROM invoices WHERE number=?',(number,)).fetchone()
            if not row or row[0]!=year: raise ValueError('Existing invoice number not found for this year. Clear it to issue a new invoice.')
        else:
            seq=db.execute('SELECT COALESCE(MAX(seq),0)+1 FROM invoices WHERE year=?',(year,)).fetchone()[0]
            if seq>999999: raise ValueError('Annual invoice sequence exhausted.')
            number=f'CHC-{year} {seq:06d}'
        data=dict(data,number=number)
        output=render(data)
        if db.execute('SELECT 1 FROM invoices WHERE number=?',(number,)).fetchone():
            db.execute('UPDATE invoices SET payload=? WHERE number=?',(json.dumps(data),number))
        else:
            db.execute('INSERT INTO invoices VALUES (?,?,?,?)',(number,year,seq,json.dumps(data)))
        return number,output
