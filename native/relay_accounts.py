"""Same-account relay allocations with one-use device possession challenges."""
import hashlib,json,re,secrets,ssl,subprocess,tempfile,pathlib,threading,time,uuid,urllib.request
from cloud import PROJECT,PUBLIC_KEY
from relay_service import valid_token,SESSION
PREFIX=b'CONFLUENCE-RELAY-PROOF/1:'
SIGNATURE=re.compile(r'[a-f0-9]{16,256}\Z')
JWT=re.compile(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\Z')
def bearer(token):
    return isinstance(token,str) and len(token)<=8192 and JWT.fullmatch(token) is not None
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def upstream(path,token,body=None):
    if not bearer(token):raise PermissionError('Account denied')
    ctx=ssl.create_default_context();ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
    req=urllib.request.Request(PROJECT+path,data=None if body is None else json.dumps(body).encode(),headers={'apikey':PUBLIC_KEY,'Authorization':'Bearer '+token,'Content-Type':'application/json','Cache-Control':'no-store'},method='GET' if body is None else 'POST')
    try:
        with opener.open(req,timeout=5) as response:
            raw=response.read(1048577)
            if len(raw)>1048576:raise ValueError()
            return json.loads(raw)
    except (OSError,ValueError):raise PermissionError('Account denied') from None
class Registry:
    def __init__(self,transport=upstream):self.transport=transport
    def pair(self,token,host,viewer):
        if not valid_token(host) or not valid_token(viewer) or host==viewer:raise ValueError('Invalid device fingerprints')
        user=self.transport('/auth/v1/user',token)
        if not isinstance(user,dict) or user.get('is_anonymous') is not False:raise PermissionError('Permanent account required')
        owner=str(uuid.UUID(user['id']))
        rows=self.transport('/rest/v1/rpc/confluence_list_native_certificates',token,{})
        if not isinstance(rows,list) or len(rows)>100:raise PermissionError('Invalid registry')
        def find(fp):
            found=[r for r in rows if r.get('public_key_fingerprint')==fp]
            if len(found)!=1:raise PermissionError('Device unavailable')
            return str(uuid.UUID(found[0]['id']))
        return owner,find(host),find(viewer)
    def certificate(self,token,device,fp):
        rows=self.transport('/rest/v1/rpc/confluence_read_native_certificate',token,{'p_id':device})
        if not isinstance(rows,list) or len(rows)!=1:raise PermissionError('Device unavailable')
        row=rows[0];raw=row.get('certificate_hex')
        if row.get('id')!=device or row.get('public_key_fingerprint')!=fp or not isinstance(raw,str) or not 2<=len(raw)<=131072:raise PermissionError('Invalid certificate')
        cert=bytes.fromhex(raw)
        if hashlib.sha256(cert).hexdigest()!=fp:raise PermissionError('Certificate mismatch')
        return cert
def verify(cert,nonce,signature):
    if not valid_token(nonce) or not isinstance(signature,str) or not SIGNATURE.fullmatch(signature) or len(signature)%2:return False
    try:
        with tempfile.TemporaryDirectory(prefix='confluence-proof-') as td:
            p=pathlib.Path(td);(p/'cert.der').write_bytes(cert);(p/'sig').write_bytes(bytes.fromhex(signature))
            pub=subprocess.run(['openssl','x509','-inform','DER','-in',str(p/'cert.der'),'-pubkey','-noout'],capture_output=True,check=True,timeout=4).stdout
            (p/'pub.pem').write_bytes(pub)
            result=subprocess.run(['openssl','dgst','-sha256','-verify',str(p/'pub.pem'),'-signature',str(p/'sig')],input=PREFIX+nonce.encode('ascii'),capture_output=True,timeout=4)
            return result.returncode==0
    except (OSError,ValueError,subprocess.SubprocessError):return False
class Accounts:
    def __init__(self,allocator,registry=None,verifier=verify,clock=time.monotonic):
        self.allocator=allocator;self.registry=registry or Registry();self.verifier=verifier;self.clock=clock
        self.lock=threading.Lock();self.challenges={};self.offers={}
    def clean(self):
        now=self.clock()
        self.challenges={n:c for n,c in self.challenges.items() if c[0]>now}
        self.offers={s:o for s,o in self.offers.items() if o[0]>now}
    def pair(self,token,body):
        return self.registry.pair(token,body.get('host'),body.get('viewer'))
    def handle(self,action,token,body):
        if not bearer(token):raise PermissionError('Account denied')
        if action=='challenge':
            if set(body)!={'host','viewer','role','session'} or body['role'] not in ('host','viewer'):raise ValueError()
            role=body['role'];sid=body['session']
            if role=='host' and sid!='' or role=='viewer' and (not isinstance(sid,str) or not SESSION.fullmatch(sid)):raise ValueError()
            owner,h,v=self.pair(token,body)
            with self.lock:
                self.clean()
                if role=='viewer':
                    offer=self.offers.get(sid)
                    if not offer or offer[1:4]!=(owner,h,v):raise PermissionError('Invitation unavailable')
                if len(self.challenges)>=64 or sum(c[1]==owner for c in self.challenges.values())>=4:raise OverflowError()
                nonce=secrets.token_hex(32)
                self.challenges[nonce]=(self.clock()+30,owner,h,v,body['host'],body['viewer'],role,sid)
                return {'nonce':nonce}
        if action=='list':
            if set(body)!={'host','viewer'}:raise ValueError()
            owner,h,v=self.pair(token,body)
            with self.lock:
                self.clean()
                return {'sessions':[sid for sid,o in self.offers.items() if o[1:4]==(owner,h,v)]}
        if action!='prove' or set(body)!={'nonce','signature'} or not valid_token(body['nonce']):raise ValueError()
        nonce=body['nonce']
        with self.lock:
            self.clean();c=self.challenges.get(nonce)
        if c is None:raise PermissionError('Challenge unavailable')
        _,owner,h,v,hfp,vfp,role,sid=c
        if self.registry.pair(token,hfp,vfp)!=(owner,h,v):raise PermissionError('Account mismatch')
        cert=self.registry.certificate(token,h if role=='host' else v,hfp if role=='host' else vfp)
        if not self.verifier(cert,nonce,body['signature']):raise PermissionError('Device proof rejected')
        with self.lock:
            self.clean()
            if self.challenges.pop(nonce,None)!=c:raise PermissionError('Challenge already consumed')
            if role=='host':
                if any(o[1]==owner for o in self.offers.values()):raise OverflowError('One pending allocation per account')
                # The allocator enforces a per-account active allocation quota, not just pending offers.
                result=self.allocator.create(900,owner=owner)
                sid=result['session'];self.offers[sid]=(self.clock()+60,owner,h,v,result['viewer_ticket'])
                return {'session':sid,'ticket':result['host_ticket'],'role':'host'}
            offer=self.offers.get(sid)
            if not offer or offer[1:4]!=(owner,h,v):raise PermissionError('Invitation unavailable')
            del self.offers[sid]
            return {'session':sid,'ticket':offer[4],'role':'viewer'}
