"""B2 SDK configuration and privacy guard tests, with no network calls."""
import os
import unittest
from unittest.mock import patch
from botocore.stub import Stubber
import cloud_storage as cs

class B2AdapterTest(unittest.TestCase):
    def setUp(self):
        cs.s3.cache_clear()
        self.addCleanup(cs.s3.cache_clear)
        self.env=patch.dict(os.environ,{'B2_ENDPOINT':'s3.us-east-005.backblazeb2.com',
            'B2_BUCKET':'ToolkitPrivateFiles','B2_KEY_ID':'fake-key-id','B2_APPLICATION_KEY':'fake-secret'})
        self.env.start();self.addCleanup(self.env.stop)

    def test_endpoint_and_real_sdk_config(self):
        c=cs.s3()
        self.assertEqual(c.meta.endpoint_url,'https://s3.us-east-005.backblazeb2.com')
        self.assertEqual(c.meta.region_name,'us-east-005')
        self.assertEqual(c.meta.config.s3['addressing_style'],'path')
        self.assertEqual(c.meta.config.signature_version,'s3v4')
        with patch.dict(os.environ,{'B2_ENDPOINT':'https://s3.us-west-004.backblazeb2.com/'}):
            self.assertEqual(cs.b2_endpoint(),('https://s3.us-west-004.backblazeb2.com','us-west-004'))
        for bad in ('http://s3.us-east-005.backblazeb2.com','https://example.org',
                    'https://s3.us-east-005.backblazeb2.com.evil.example',
                    'https://s3.us-east-005.backblazeb2.com/ToolkitPrivateFiles',
                    'https://s3.us-east-005.backblazeb2.com?key=abc'):
            with patch.dict(os.environ,{'B2_ENDPOINT':bad}),self.assertRaises(RuntimeError):
                cs.b2_endpoint()

    def test_real_sdk_stub_privacy_check(self):
        c=cs.s3()
        params={'Bucket':'ToolkitPrivateFiles'}
        with Stubber(c) as stub:
            stub.add_response('head_bucket',{},params)
            stub.add_response('get_bucket_acl',{'Owner':{'ID':'owner'},'Grants':[{'Grantee':{'ID':'owner','Type':'CanonicalUser'},'Permission':'FULL_CONTROL'}]},params)
            cs.verify_private_bucket()
            stub.assert_no_pending_responses()

    def test_real_sdk_stub_encrypted_upload(self):
        import hashlib
        c=cs.s3();data=b'test';digest=hashlib.sha256(data).hexdigest()
        with Stubber(c) as stub:
            stub.add_response('put_object',{}, {'Bucket':'ToolkitPrivateFiles','Key':'toolkit/test',
                'Body':data,'ContentType':'text/plain','ServerSideEncryption':'AES256','Metadata':{'sha256':digest}})
            self.assertEqual(cs.put_object('toolkit/test',data,'text/plain'),digest)
            stub.assert_no_pending_responses()
