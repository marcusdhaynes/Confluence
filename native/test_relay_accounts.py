import hashlib,os,pathlib,ssl,subprocess,tempfile,threading,unittest
from relay_service import Allocator
from relay_accounts import Accounts,Registry,PREFIX,verify
class Fake:
    def __init__(self,certs):self.certs=certs
    def pair(self,token,h,v):
        if h==v or h not in self.certs or v not in self.certs:raise PermissionError()
        return token,h,v
    def certificate(self,token,device,fp):return self.certs[device]
class AccountTests(unittest.TestCase):
    def test_proof_target_isolation_and_one_use(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);certs={};keys={}
            for i in range(3):
                key=root/f'key{i}.pem';cert=root/f'cert{i}.der'
                subprocess.run(['openssl','req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1','-nodes','-days','1','-subj','/CN=fixture','-keyout',str(key),'-outform','DER','-out',str(cert)],check=True,capture_output=True,timeout=10)
                raw=cert.read_bytes();fp=hashlib.sha256(raw).hexdigest();certs[fp]=raw;keys[fp]=key
            host,viewer,other=certs
            a=Allocator('127.0.0.1','127.0.0.1',0,2);accounts=Accounts(a,Fake(certs))
            token='one.account.jwt';wrong='two.account.jwt';pair={'host':host,'viewer':viewer}
            def proof(nonce,fp):
                return {'nonce':nonce,'signature':subprocess.run(['openssl','dgst','-sha256','-sign',str(keys[fp])],input=PREFIX+nonce.encode(),capture_output=True,check=True,timeout=4).stdout.hex()}
            try:
                n=accounts.handle('challenge',token,{**pair,'role':'host','session':''})['nonce']
                with self.assertRaises(PermissionError):accounts.handle('prove',token,proof(n,other))
                with self.assertRaises(PermissionError):accounts.handle('prove',wrong,proof(n,host))
                h=accounts.handle('prove',token,proof(n,host));sid=h['session']
                with self.assertRaises(PermissionError):accounts.handle('prove',token,proof(n,host))
                self.assertEqual(accounts.handle('list',wrong,pair)['sessions'],[])
                self.assertEqual(accounts.handle('list',token,{'host':host,'viewer':other})['sessions'],[])
                self.assertEqual(accounts.handle('list',token,pair)['sessions'],[sid])
                with self.assertRaises(PermissionError):accounts.handle('challenge',token,{'host':host,'viewer':other,'role':'viewer','session':sid})
                n=accounts.handle('challenge',token,{**pair,'role':'viewer','session':sid})['nonce']
                with self.assertRaises(PermissionError):accounts.handle('prove',token,proof(n,host))
                v=accounts.handle('prove',token,proof(n,viewer))
                self.assertEqual(v['session'],sid);self.assertNotEqual(v['ticket'],h['ticket'])
                self.assertIsNotNone(a.claim(h['ticket'],'host'));self.assertIsNotNone(a.claim(v['ticket'],'viewer'))
                self.assertEqual(accounts.handle('list',token,pair)['sessions'],[])
                self.assertIsNone(a.claim(v['ticket'],'viewer'))
                n=accounts.handle('challenge',token,{**pair,'role':'host','session':''})['nonce']
                with self.assertRaises(OverflowError):accounts.handle('prove',token,proof(n,host))
            finally:a.close()
    def test_registry_rejects_anonymous_and_unregistered(self):
        def transport(path,token,body=None):
            return {'id':'00000000-0000-4000-8000-000000000001','is_anonymous':True}
        with self.assertRaises(PermissionError):Registry(transport).pair('a.b.c','a'*64,'b'*64)
    @unittest.skipUnless(os.environ.get('CONFLUENCE_TEST_NATIVE'),'Requires compiled native signer')
    def test_native_signer_https_roundtrip(self):
        from relay_service import HttpsServer
        from relay_client import account_ticket,redeem
        native=os.environ['CONFLUENCE_TEST_NATIVE']
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);certs={};keys={}
            for i in range(2):
                c=root/f'identity{i}.der';k=root/f'private{i}.der'
                subprocess.run([native,'--generate-identity','--cert',str(c),'--key',str(k)],check=True,capture_output=True,timeout=10)
                raw=c.read_bytes();fp=hashlib.sha256(raw).hexdigest();certs[fp]=raw;keys[fp]=str(k)
            host,viewer=certs
            cert=root/'tls.pem';key=root/'tls-key.pem'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(cert)],check=True,capture_output=True,timeout=15)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
            a=Allocator('127.0.0.1','127.0.0.1',0,2)
            with HttpsServer(('127.0.0.1',0),a,'a'*64,ctx,Accounts(a,Fake(certs))) as server:
                worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
                url='https://localhost:'+str(server.server_address[1]);token='test.account.jwt'
                try:
                    h=account_ticket(url,token,host,viewer,'host',native,keys[host],str(cert))
                    with self.assertRaises(RuntimeError):account_ticket(url,token,host,viewer,'viewer',native,keys[host],str(cert))
                    v=account_ticket(url,token,host,viewer,'viewer',native,keys[viewer],str(cert))
                    hr,hcfg,_=redeem(url,h,'host',str(cert));vr,vcfg,_=redeem(url,v,'viewer',str(cert))
                    self.assertEqual(hr,vr);self.assertNotEqual(hcfg['key'],vcfg['key'])
                    with self.assertRaises(ValueError):account_ticket(url,token,host,viewer,'viewer',native,keys[viewer],str(cert))
                finally:server.shutdown();worker.join(3)
if __name__=='__main__':unittest.main()
