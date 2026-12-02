import csv, io, datetime, urllib.request
from functools import lru_cache
@lru_cache(maxsize=40)
def rate(year):
    if not 2015 <= year <= datetime.date.today().year: raise ValueError('Year outside supported range')
    url=f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv'
    with urllib.request.urlopen(url,timeout=12) as r: rows=list(csv.DictReader(io.StringIO(r.read(2000000).decode('utf-8-sig'))))
    values=[]
    for row in rows:
        d=datetime.datetime.strptime(row['Date'],'%m/%d/%Y').date()
        if d.year==year: values.append((d,row['1 Yr']))
    d,v=min(values)
    if d.month!=1 or d.day>5: raise ValueError('First business day rate unavailable')
    return {'year':year,'rate':max(1.5,float(v)),'treasury':float(v),'date':d.isoformat()}
