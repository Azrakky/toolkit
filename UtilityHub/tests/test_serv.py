import os,tempfile,unittest,io,zipfile
from serv_generator import model, storage,exports
from serv_generator.example import EXAMPLE
class TestServ(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();os.environ['SERV_DATA_DIR']=self.tmp.name
    def tearDown(self):
        self.tmp.cleanup();os.environ.pop('SERV_DATA_DIR',None)
    def test_example(self):
        d=model.clean(EXAMPLE);s=model.summary(d)
        self.assertEqual(s['units'],12);self.assertEqual(s['known'],'13000.00');self.assertIsNone(s['total']);self.assertEqual(s['scheduled'],'13000.00')
        self.assertIn('Total project cost: Pending',model.email(d))
    def test_storage_and_export(self):
        d=storage.save(EXAMPLE,'admin');self.assertEqual(len(storage.listing()),1)
        self.assertTrue(exports.pdf(d).startswith(b'%PDF'));self.assertTrue(zipfile.is_zipfile(io.BytesIO(exports.docx(d))))
        with zipfile.ZipFile(io.BytesIO(exports.package(d))) as z:self.assertIn('SERV.pdf',z.namelist())
        saved=storage.attach(d['id'],d['revision'],'notes.txt','text/plain',b'test','Document','admin')
        self.assertEqual(storage.file(saved['id'],saved['attachments'][0]['id'])[2],b'test')
        with self.assertRaises(storage.Conflict):storage.save(d,'admin')
        self.assertEqual(len(storage.remove(saved['id'],saved['revision'],saved['attachments'][0]['id'],'admin')['attachments']),0)
if __name__=='__main__':unittest.main()
