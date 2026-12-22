import base64, io, json, os, tempfile, threading, unittest, zipfile
from datetime import date
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import fitz
from docx import Document
from openpyxl import Workbook,load_workbook
from lease_renewal_reminders.excel_parser import analyze, detect, summary
from lease_renewal_reminders.notice_generator import output,settings, date_warning
from lease_renewal_reminders.tracking import export_tracker
from lease_renewal_reminders import routes
from main import Handler
import access

def workbook():
    b=Workbook();w=b.active;w.title='Renewals'
    w.append(['Renewal tracker']);w.append(['', 'Unit','Tenant','','','Lease Expiration','','Current Rent','Renewal Proposal Sent','Renewal Selection','Lease Sent','Lease Signing Status','Renewal Completed','Notice to Vacate','Approved Renewal Rent','Month-to-Month Rent','Lease Agreement ID','Renewal Effective Date','Reminder Count','Last Reminder Date','Renewal Status'])
    def row(unit,name,sel='',sent='No',sign='',done='No',vacate='No',approved=None,mtm=None,agreement='',status='',prop='Yes',rent=1040):
        w.append(['',unit,name,'','','2026-12-31','',rent,prop,sel,sent,sign,done,vacate,approved,mtm,agreement,'2027-01-01',0,'',status])
    row('800-1A','Example One');row('504-1B','Example Two','12 month','No','not sent')
    row('900-2A','Example Three','12 month','Yes','awaiting signature',approved=1100,mtm=1300)
    row('207-1A','Example Four','12 month','Yes','Partially signed')
    row('807-2B','Example Five','12 month','Yes','fully signed','Yes')
    row('219-1A','Example Six','Month-to-month')
    row('409-1A','Example Seven',vacate='Yes')
    row('819-1B','Example Eight','12 month','Yes','unknown')
    row('825-1B','Example Nine','12 month','Yes','fully signed','No') # contradiction
    row('847-1A','Example Ten','12 month','Yes','Partially signed',agreement='lease-10')
    row('847-1A','Example Eleven','12 month','Yes','Partially signed',agreement='lease-10')
    row('852-1A','Example Twelve','12 month','Yes','fully signed','Yes',agreement='lease-11')
    row('852-1A','Example Thirteen','12 month','Yes','Partially signed',agreement='lease-11')
    row('830-1B','VACANT')
    row('810-1B','Example Fourteen',prop='No',status='pending')
    w.append([]);w.append(['Total','','','','','','','=SUM(H3:H17)'])
    w['B3'].number_format='@';b.create_sheet('Untouched')['A1']='=1+2'
    out=io.BytesIO();b.save(out);return out.getvalue()

class ReminderTest(unittest.TestCase):
    def setUp(self):
        self.raw=workbook(); self.i=detect(self.raw)
        self.rows,self.m=analyze(self.raw,self.i['sheet'],self.i['header'],self.i['mapping'])
        self.s=settings({'issue':'2026-12-20','effective':'2027-01-01','resident_dates':True})
        self.eligible=[r for r in self.rows if r['eligible']]
    def test_status_and_order(self):
        self.assertEqual(self.i['header'],2)
        self.assertEqual([r['category'] for r in self.rows[:9]],['No selection','Selected, lease not sent','Sent, unsigned','Partially signed','Completed','Confirmed month-to-month','Notice to vacate','Manual review','Manual review'])
        self.assertEqual(len(self.eligible),5)
        self.assertEqual([r['row'] for r in self.eligible],[3,4,5,6,12])
        self.assertIn('Example Eleven',self.eligible[-1]['name'])
        self.assertEqual(self.eligible[-1]['source_rows'],[12,13])
        self.assertEqual(self.rows[11]['category'],'Manual review')
        self.assertTrue(self.rows[12]['duplicate'])
        self.assertEqual(self.rows[-1]['category'],'Manual review')
        self.assertEqual(self.rows[2]['proposed'],'$1,100.00')
        self.assertEqual(self.rows[0]['proposed'],'$1,050.00')
        self.assertTrue(self.rows[1]['address'].startswith('504 S. Marlyn Ave.'))
        self.assertTrue(self.rows[2]['address'].startswith('900 Garden Dr.'))
        self.assertFalse(date_warning(self.rows[0],self.s))
    def test_formats(self):
        pdf,name,_=output(self.eligible,self.s,'pdf')
        self.assertEqual(name,'EVMG_Lease_Renewal_Reminders_2026-12-20.pdf')
        with fitz.open(stream=pdf,filetype='pdf') as d:
            self.assertEqual(len(d),5)
            for page,r in zip(d,self.eligible):
                txt=page.get_text();self.assertIn(r['name'],txt);self.assertIn('freddy@storkpm.com',txt)
                self.assertIn('essexvillagemarlyngardens@storkpm.com',txt)
                self.assertEqual(len(page.get_images()),3)
                rect=page.search_for('Essex, MD 21221')[0]
                self.assertLess(rect.y1,264)
                self.assertEqual(tuple(page.rect)[2:],(612.0,792.0))
        d=Document(io.BytesIO(output(self.eligible,self.s,'docx')[0]))
        self.assertEqual(sum('LEASE RENEWAL REMINDER'==p.text for p in d.paragraphs),5)
        for fmt in ['zip-docx','zip-pdf']:
            with zipfile.ZipFile(io.BytesIO(output(self.eligible,self.s,fmt)[0])) as z:
                self.assertEqual(len(z.namelist()),5);self.assertTrue(z.namelist()[0].startswith('3 E.One 800-1A'))
        personal={**self.s,'personalized':True}
        with fitz.open(stream=output([self.eligible[1]],personal,'pdf')[0],filetype='pdf') as d:
            self.assertNotIn('search your email',d[0].get_text().lower())
    def test_tracker_preservation(self):
        raw=export_tracker(self.raw,self.i['sheet'],self.i['header'],self.m,{3:{'count':1,'last':'2026-12-20','generated':'2026-12-20','reminder_effective':'2027-02-01'}})
        w=load_workbook(io.BytesIO(raw));s=w['Renewals']
        self.assertEqual(w['Untouched']['A1'].value,'=1+2')
        self.assertEqual(s['B3'].number_format,'@')
        original=load_workbook(io.BytesIO(self.raw))['Renewals']
        formula_row=next(c.row for c in original['H'] if c.data_type=='f')
        self.assertEqual(s.cell(formula_row,8).value,'=SUM(H3:H17)')
        self.assertEqual(s['R3'].value,'2027-01-01');self.assertEqual(s['S3'].value,1);self.assertEqual(s['T3'].value,'2026-12-20')
        self.assertEqual(load_workbook(io.BytesIO(self.raw))['Renewals']['S3'].value,0)
    def test_authenticated_routes(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        root=f'http://127.0.0.1:{server.server_port}'
        import time
        access.SESSIONS['test-a']=('admin',time.monotonic()+600)
        access.SESSIONS['test-b']=('assistant',time.monotonic()+600)
        def req(action,payload,cookie='test-a'):
            r=Request(root+'/api/lease-renewal-reminders/'+action,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Cookie':'uh_session='+cookie})
            with urlopen(r,timeout=30) as response:
                raw=response.read();return json.loads(raw) if response.headers.get_content_type()=='application/json' else raw
        try:
            with self.assertRaises(HTTPError) as unauthorized:req('analyze',{},'not-signed-in')
            self.assertEqual(unauthorized.exception.code,401)
            j=req('upload',{'filename':'fake.xlsx','file':base64.b64encode(self.raw).decode()})['job']
            with self.assertRaises(HTTPError):req('analyze',{'job':j},'test-b')
            payload={'job':j,'rows':[3],'settings':{'issue':'2026-12-20','effective':'2027-01-01'},'format':'pdf'}
            self.assertTrue(req('preview',payload).startswith(b'%PDF'))
            self.assertTrue(req('generate',payload).startswith(b'%PDF'))
            self.assertEqual(req('analyze',{'job':j})['records'][0]['count'],0)
            req('generate',payload);self.assertEqual(req('analyze',{'job':j})['records'][0]['count'],0)
            delivery={'job':j,'rows':[3],'method':'Hand-delivered','delivered_date':'2026-12-20'}
            self.assertEqual(req('mark-delivered',delivery)['marked'],1)
            self.assertEqual(req('mark-delivered',delivery)['marked'],0)
            self.assertEqual(req('analyze',{'job':j})['records'][0]['count'],1)
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(req('export-tracker',{'job':j,'issue':'2026-12-20'}))))
            req('reset',{'job':j})
            with self.assertRaises(HTTPError):req('analyze',{'job':j})
        finally:
            server.shutdown();server.server_close();routes.JOBS.clear();access.SESSIONS.pop('test-a',None);access.SESSIONS.pop('test-b',None)

if __name__=='__main__':unittest.main()
