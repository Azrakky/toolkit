"""Offline cloud tests with fake Mongo and S3; no live credentials or network."""
import os,io,json,base64,unittest,tempfile,threading,time
from unittest.mock import patch
from contextlib import ExitStack
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
try:import mongomock
except ImportError:mongomock=None
import cloud_storage as cs,accounts,access,main,preferences,private_files,ledger_cloud,migration
from serv_generator import storage,mongo_storage,local_storage
from serv_generator.example import EXAMPLE

class FakeS3:
    def __init__(self):self.objects={}
    def head_bucket(self,**kw):assert kw['Bucket']=='ToolkitPrivateFiles'
    def get_bucket_acl(self,**kw):
        self.head_bucket(**kw)
        return {'Owner':{'ID':'owner'},'Grants':[{'Grantee':{'Type':'CanonicalUser','ID':'owner'},'Permission':'FULL_CONTROL'}]}
    def put_object(self,**kw):
        self.head_bucket(**kw);assert kw['ServerSideEncryption']=='AES256';self.objects[kw['Key']]=kw['Body']
    def get_object(self,**kw):return {'Body':io.BytesIO(self.objects[kw['Key']])}
    def delete_object(self,**kw):self.objects.pop(kw['Key'],None)

@unittest.skipIf(mongomock is None,'Install requirements-dev.txt for offline cloud tests.')
class CloudTest(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.db=mongomock.MongoClient().utilityhub;self.s3=FakeS3()
        self.stack.enter_context(patch.dict(os.environ,{'STORAGE_MODE':'cloud','SESSION_SECRET':'test-secret-not-production-'*3,'COOKIE_SECURE':'1','MONGODB_DATABASE':'utilityhub','B2_BUCKET':'ToolkitPrivateFiles','ADMIN_USERNAME':'testadmin','ADMIN_PASSWORD':'test-admin-long-password','UTILITYHUB_ASSISTANT_USERNAME':'testassistant','UTILITYHUB_ASSISTANT_PASSWORD':'test-assistant-long-password'}))
        for m in (cs,accounts,access,main,preferences,private_files,ledger_cloud,migration,mongo_storage):
            self.stack.enter_context(patch.object(m,'mongo',lambda:self.db))
        self.stack.enter_context(patch.object(cs,'s3',lambda:self.s3))
        self.stack.enter_context(patch.object(self.db,'command',lambda *a,**k:{'ok':1}))
        cs.initialize()
    def test_account_hash_restart_and_scoped_session(self):
        self.assertTrue(accounts.verify('admin','testadmin','test-admin-long-password'))
        self.assertFalse(accounts.verify('assistant','testadmin','test-admin-long-password'))
        self.assertNotEqual(self.db.accounts.find_one({'_id':'admin'})['digest'],'test-admin-long-password')
        with patch.dict(os.environ,{'ADMIN_PASSWORD':'different-long-password'}):
            accounts.bootstrap();self.assertTrue(accounts.verify('admin','testadmin','test-admin-long-password'))
            self.assertFalse(accounts.verify('admin','testadmin','different-long-password'))
        self.assertNotEqual(cs.token_id('a'),'a')
    def test_serv_attachment_and_conflict(self):
        x=storage.save(EXAMPLE,'admin')
        y=storage.attach(x['id'],x['revision'],'a.txt','text/plain',b'fabricated','Document','admin')
        fid=y['attachments'][0]['id']
        self.assertEqual(storage.file(x['id'],fid)[2],b'fabricated')
        self.assertEqual(len(self.s3.objects),1);self.assertNotIn(b'fabricated',str(self.db.serv_records.find_one()).encode())
        with self.assertRaises(storage.Conflict):storage.save(x,'admin')
        self.assertEqual(storage.load(x['id'])['revision'],2)
        self.assertEqual(len(storage.remove(x['id'],2,fid,'admin')['attachments']),0)
        self.assertEqual(self.s3.objects,{})
    def test_ledger_snapshot_and_preferences(self):
        fixture={'updated':'2026-01-01','records':[{'id':'x','name':'Fake'}],'invalid':[],'duplicates':0}
        ledger_cloud.install(fixture);self.assertEqual(ledger_cloud.load(),fixture)
        new={**fixture,'records':[{'id':'y','name':'Fake Two'}]}
        ledger_cloud.install(new);self.assertEqual(ledger_cloud.load(),new)
        self.assertEqual(self.db.ledger_records.count_documents({}),1)
        self.assertEqual(preferences.save('admin','overview',{'occupied':'1'},0)['revision'],1)
        self.assertIsNone(preferences.save('admin','overview',{'occupied':'2'},0))
        self.assertIsNone(preferences.get('assistant','overview')['value'])
    def test_private_files_and_digest(self):
        x=private_files.add('admin','fake.txt',b'fabricated')
        self.assertEqual(private_files.records('admin','documents')[0]['id'],x['id'])
        self.assertEqual(private_files.records('assistant','documents'),[])
        with self.assertRaises(ValueError):private_files.lookup('assistant',x['id'])
        r=private_files.lookup('admin',x['id'])
        self.assertEqual(cs.get_object(r['key'],r['sha256']),b'fabricated')
        self.s3.objects[r['key']]=b'changed'
        with self.assertRaises(RuntimeError):cs.get_object(r['key'],r['sha256'])
    def test_full_root_dashboard(self):
        main.verify_dashboard()
        self.assertEqual(len(main.GADGETS),13)
        server=ThreadingHTTPServer(('127.0.0.1',0),main.Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        root=f'http://127.0.0.1:{server.server_port}'
        try:
            with urlopen(root+'/api/health',timeout=5) as r:
                health=json.load(r)
                self.assertEqual(health['version'],main.VERSION)
                self.assertEqual(health['gadget_count'],13)
            with urlopen(root+'/',timeout=5) as r:
                self.assertTrue(r.url.endswith('/login.html'))
            with urlopen(Request(root+'/api/login',data=json.dumps({'username':'testadmin','password':'test-admin-long-password'}).encode(),headers={'Content-Type':'application/json'}),timeout=8) as r:
                token=r.headers['Set-Cookie'].split(';')[0]
            def get(path):
                return urlopen(Request(root+path,headers={'Cookie':token}),timeout=8)
            with get('/') as r:
                markup=r.read().decode()
                self.assertIn('UtilityHub — Dashboard',markup)
                self.assertNotIn('C&amp;H Invoice Generator',markup)
                self.assertEqual(markup.count('class="gadget-name"'),13)
            with get('/api/gadgets') as r:
                self.assertEqual(len(json.load(r)['gadgets']),13)
            for g in main.GADGETS:
                if g['path']:
                    with get(g['path']) as r:self.assertEqual(r.status,200)
            with self.assertRaises(HTTPError) as e:get('/gadgets/ch-invoice/')
            self.assertEqual(e.exception.code,404)
        finally:server.shutdown();server.server_close()

    def test_http_authorization_and_session_reuse(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),main.Handler)
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        root=f'http://127.0.0.1:{server.server_port}'
        def req(path,body=None,cookie=None):
            hdr={'Content-Type':'application/json'}
            if cookie:hdr['Cookie']=cookie
            return urlopen(Request(root+path,data=None if body is None else json.dumps(body).encode(),headers=hdr),timeout=10)
        try:
            with self.assertRaises(HTTPError) as e:req('/api/private-files/list')
            self.assertEqual(e.exception.code,401)
            with req('/api/login',{'username':'testadmin','password':'test-admin-long-password'}) as resp:
                raw=resp.headers['Set-Cookie'];self.assertIn('Secure',raw);self.assertIn('HttpOnly',raw);self.assertIn('SameSite=Strict',raw);cookie=raw.split(';')[0]
            self.assertEqual(self.db.sessions.count_documents({}),1)
            access.SESSIONS.clear()
            with req('/api/me',cookie=cookie) as r:self.assertEqual(json.load(r)['role'],'admin')
            with req('/api/settings',{'display_name':'My Toolkit'},cookie) as r:self.assertTrue(json.load(r)['ok'])
            with req('/api/settings',cookie=cookie) as r:self.assertEqual(json.load(r)['display_name'],'My Toolkit')
            with self.assertRaises(HTTPError) as e:req('/api/ch-invoices/history',cookie=cookie)
            self.assertEqual(e.exception.code,404)
            with req('/api/private-files/upload',{'name':'test.txt','data':base64.b64encode(b'abc').decode()},cookie) as r:fid=json.load(r)['id']
            with req('/api/private-files/download?id='+fid,cookie=cookie) as r:self.assertEqual(r.read(),b'abc')
        finally:server.shutdown();server.server_close()
    def test_guardrails(self):
        with patch.dict(os.environ,{'MONGODB_DATABASE':'cnhc'}):
            with self.assertRaises(RuntimeError):cs.database_name()
        with patch.dict(os.environ,{'B2_BUCKET':'CH_Private_Files'}):
            with self.assertRaises(RuntimeError):cs.bucket_name()
    def test_public_bucket_refused(self):
        with patch.object(self.s3,'get_bucket_acl',return_value={'Owner':{'ID':'owner'},'Grants':[{'Grantee':{'Type':'Group','URI':'http://acs.amazonaws.com/groups/global/AllUsers'},'Permission':'READ'}]}):
            with self.assertRaises(RuntimeError):cs.initialize()
            self.assertEqual(cs.health()['objects'],'unavailable')
    def test_migrate_actual_legacy_fixture(self):
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'SERV_DATA_DIR':td,'ACCOUNT_DATA_DIR':td}):
            root=Path(td)
            x=local_storage.save(EXAMPLE,'admin')
            x=local_storage.attach(x['id'],x['revision'],'a.txt','text/plain',b'migration','Document','admin')
            # Existing cloud accounts not replaced. Only fixtures are present.
            a,s,l,settings,orphans=migration.inventory(root)
            self.assertEqual(len(s),1);self.assertEqual(orphans,0)
            # Simulate existing objects not found using SDK-shaped errors.
            from botocore.exceptions import ClientError
            old_get=self.s3.get_object
            def get(**kw):
                if kw['Key'] not in self.s3.objects:raise ClientError({'Error':{'Code':'NoSuchKey'}},'GetObject')
                return old_get(**kw)
            self.s3.get_object=get
            migration.migrate(root,False)
            self.assertEqual(self.db.serv_records.count_documents({}),0)
            migration.migrate(root,True);migration.migrate(root,True)
            self.assertEqual(storage.file(x['id'],x['attachments'][0]['id'])[2],b'migration')
            self.assertEqual(storage.load(x['id'])['revision'],2)
