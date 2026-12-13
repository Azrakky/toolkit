from datetime import date
from calendar import monthrange
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
import re

def money(value):
    try: n=Decimal(str(value))
    except (InvalidOperation, ValueError): raise ValueError('Enter a valid payment amount.')
    if not n.is_finite() or n<0 or n>999999 or n!=n.quantize(Decimal('.01')): raise ValueError('Amounts must be nonnegative with at most two decimal places.')
    return n.quantize(Decimal('.01'))

def calculate(data):
    address=str(data.get('address','')).strip(); unit=str(data.get('unit','')).strip().upper()
    if re.fullmatch(r'[24589]\d{2}',address):
        address += ' '+{'2':'S. Marlyn Ave.','4':'S. Marlyn Ave.','5':'S. Marlyn Ave.','8':'Brunswick Rd.','9':'Garden Dr.'}[address[0]]
    if not re.fullmatch(r'\d{1,5}\s+[^\r\n]{2,100}',address) or not re.search('[A-Za-z]',address): raise ValueError('Enter a valid street address including building number.')
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9-]{0,11}',unit): raise ValueError('Enter a valid unit number.')
    if not re.search(r'Essex,?\s+MD\.?\s+21221$',address,re.I): address=address.rstrip(', ')+', Essex, MD 21221'
    try: day=date.fromisoformat(data.get('date','')); assert 1900<=day.year<=9998
    except (ValueError,TypeError,AssertionError): raise ValueError('Enter a valid move-in date.')
    rent=money(data.get('rent','')); enabled=data.get('extra') is True
    charges=[]
    if enabled:
        raw=data.get('charges',[{'description':data.get('description',''),'amount':data.get('amount','')}])
        if not isinstance(raw,list) or not raw or len(raw)>100: raise ValueError('Enter between 1 and 100 additional charges.')
        for item in raw:
            if not isinstance(item,dict): raise ValueError('Invalid charge.')
            desc=str(item.get('description','')).strip()
            if not desc or len(desc)>60 or '\n' in desc or '\r' in desc: raise ValueError('Enter a description for each charge (60 characters maximum).')
            charges.append(dict(description=desc,amount=money(item.get('amount',''))))
    extra=sum((c['amount'] for c in charges),Decimal('0.00'))
    days=monthrange(day.year,day.month)[1]; occupied=days-day.day+1
    prorated=(rent*occupied/days).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    def following(n): return date(day.year+(day.month-1+n)//12,(day.month-1+n)%12+1,1)
    return dict(address=address,unit=unit,building=address.split()[0],day=day,rent=rent,extra=extra,enabled=enabled,charges=charges,total=rent*2+extra,prorated=prorated,next=following(1),regular=following(2))
