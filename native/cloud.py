"""Native account certificate discovery; no persistent account credentials."""
import hashlib
import json
import pathlib
import re
import time
import urllib.request
import urllib.error
import subprocess
import tempfile
import uuid

PROJECT='https://tbrqqjrzknhdnwcpkqro.supabase.co'
PUBLIC_KEY='sb_publishable_BlALANbrrBPf_0IHiuL7HQ_55P6XiTS'
RPC={'confluence_register_native_certificate','confluence_list_native_certificates','confluence_read_native_certificate','confluence_revoke_device'}
HEX=re.compile(r'^[a-f0-9]{64}$')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('Unexpected account redirect')

def request(path,body,token=None):
    headers={'apikey':PUBLIC_KEY,'Content-Type':'application/json','Cache-Control':'no-store'}
    if token:headers['Authorization']='Bearer '+token
    req=urllib.request.Request(PROJECT+path,data=json.dumps(body).encode(),headers=headers,method='POST')
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=15) as response:
            raw=response.read(1024*1024+1)
            if len(raw)>1024*1024:raise ValueError('Account response too large')
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raise RuntimeError('Account request failed ('+str(e.code)+').') from None

class Account:
    # Desktop serializes operations in one worker at a time.
    def __init__(self,transport=request,clock=time.monotonic):
        self.transport=transport;self.clock=clock;self.clear()
    def clear(self):self.token=None;self.refresh=None;self.expires=0
    @property
    def signed_in(self):return bool(self.token)
    def _set(self,data):
        if not isinstance(data,dict) or not isinstance(data.get('access_token'),str) or not isinstance(data.get('refresh_token'),str) or not isinstance(data.get('expires_in'),(int,float)) or not 0<data['expires_in']<=86400:
            raise ValueError('Invalid account response')
        self.token=data['access_token'];self.refresh=data['refresh_token'];self.expires=self.clock()+data['expires_in']
    def signin(self,email,password):
        self.clear()
        if not email.strip() or not password:raise ValueError('Email and password required')
        self._set(self.transport('/auth/v1/token?grant_type=password',{'email':email.strip(),'password':password}))
    def signout(self):
        token=self.token;self.clear()
        if token:self.transport('/auth/v1/logout?scope=local',{},token)
    def rpc(self,name,args=None):
        if name not in RPC or not self.token:raise ValueError('Sign in first')
        if self.clock()+30>=self.expires:
            try:self._set(self.transport('/auth/v1/token?grant_type=refresh_token',{'refresh_token':self.refresh}))
            except Exception:self.clear();raise
        return self.transport('/rest/v1/rpc/'+name,args or {},self.token)
    def list(self):
        rows=self.rpc('confluence_list_native_certificates')
        if not isinstance(rows,list) or len(rows)>100:raise ValueError('Invalid device list')
        for row in rows:
            uuid.UUID(row['id'])
            if not HEX.fullmatch(row['public_key_fingerprint']) or not isinstance(row['display_name'],str) or not 1<=len(row['display_name'])<=120:raise ValueError('Invalid device record')
        return rows
    def register(self,name,cert,key,native):
        name=name.strip()
        if not 1<=len(name)<=120:raise ValueError('Enter a device name')
        cert=pathlib.Path(cert)
        if not 1<=cert.stat().st_size<=65536:raise ValueError('Invalid certificate size')
        raw=cert.read_bytes()
        # Validate the exact snapshot locally before uploading, never the private key.
        with tempfile.TemporaryDirectory(prefix='confluence-cert-check-') as td:
            snapshot=pathlib.Path(td)/'public.der';snapshot.write_bytes(raw)
            subprocess.run([native,'--check-identity','--cert',str(snapshot),'--key',key],check=True,capture_output=True,timeout=10)
        return self.rpc('confluence_register_native_certificate',{'p_name':name,'p_certificate_hex':raw.hex()})
    def read(self,device):
        uid=str(uuid.UUID(device['id']))
        rows=self.rpc('confluence_read_native_certificate',{'p_id':uid})
        if not isinstance(rows,list) or len(rows)!=1:raise ValueError('Device revoked or unavailable')
        row=rows[0];encoded=row['certificate_hex']
        if row['id']!=uid or not isinstance(encoded,str) or not 2<=len(encoded)<=131072 or not re.fullmatch(r'[a-f0-9]+',encoded):raise ValueError('Invalid certificate record')
        raw=bytes.fromhex(encoded)
        digest=hashlib.sha256(raw).hexdigest()
        if digest!=row['public_key_fingerprint'] or digest!=device['public_key_fingerprint']:raise ValueError('Certificate fingerprint changed')
        return raw
    def export(self,device,path,native):
        raw=self.read(device)
        with tempfile.TemporaryDirectory(prefix='confluence-public-check-') as td:
            snapshot=pathlib.Path(td)/'public.der';snapshot.write_bytes(raw)
            subprocess.run([native,'--check-public-cert','--cert',str(snapshot)],check=True,capture_output=True,timeout=10)
        with pathlib.Path(path).open('xb') as out:out.write(raw)
        return str(pathlib.Path(path).resolve())
    def revoke(self,device):
        return self.rpc('confluence_revoke_device',{'p_id':str(uuid.UUID(device['id']))})
