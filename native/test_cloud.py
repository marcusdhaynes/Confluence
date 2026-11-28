import hashlib
import unittest
from cloud import Account
ID='a0000000-0000-4000-8000-000000000001'
RAW=b'\x30\x02\x01\x00'
ROW={'id':ID,'display_name':'Example','public_key_fingerprint':hashlib.sha256(RAW).hexdigest()}
class CloudTests(unittest.TestCase):
    def test_owner_client_lifecycle_and_digest(self):
        calls=[];clock=[0]
        def transport(path,body,token=None):
            calls.append((path,body,token))
            if path.startswith('/auth/v1/token'):return {'access_token':'access','refresh_token':'refresh','expires_in':60}
            if path.endswith('list_native_certificates'):return [ROW]
            if path.endswith('read_native_certificate'):return [dict(ROW,certificate_hex=RAW.hex())]
            if path.endswith('revoke_device'):return True
        account=Account(transport,lambda:clock[0])
        account.signin('test@example.invalid','password')
        self.assertEqual(account.list(),[ROW]);self.assertEqual(account.read(ROW),RAW)
        with self.assertRaises(ValueError):account.read(dict(ROW,public_key_fingerprint='a'*64))
        clock[0]=40;self.assertTrue(account.revoke(ROW))
        self.assertTrue(any('refresh_token' in path for path,_,_ in calls))
        account.signout();self.assertFalse(account.signed_in)
        with self.assertRaises(ValueError):account.list()
    def test_revoked_certificate_fails_closed(self):
        account=Account(lambda *a:[]);account.token='access';account.expires=1e20
        with self.assertRaises(ValueError):account.read(ROW)
if __name__=='__main__':unittest.main()
