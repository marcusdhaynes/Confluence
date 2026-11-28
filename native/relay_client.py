"""TLS-verified allocation API client. Role tickets are one-time secrets."""
import argparse,json,os,re,ssl,sys,urllib.error,urllib.parse,urllib.request
from relay import address
TOKEN=re.compile(r'[0-9a-f]{64}\Z')
SESSION=re.compile(r'[0-9a-f]{32}\Z')
def valid_token(x):return isinstance(x,str) and TOKEN.fullmatch(x) is not None
def origin(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme!='https' or not u.hostname or u.username is not None or u.password is not None or u.query or u.fragment or u.path not in ('','/') or any(c.isspace() for c in url):
        raise ValueError('Use the trusted HTTPS relay service origin')
    _=u.port
    return url.rstrip('/')
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def request(url,path,token,body,ca=None):
    if path.startswith('/v1/account/'):
        if not isinstance(token,str) or len(token)>8192 or not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+',token):raise ValueError('Sign in first')
    elif not valid_token(token):raise ValueError('Expected a fresh 64-character relay credential')
    ctx=ssl.create_default_context(cafile=ca);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
    req=urllib.request.Request(origin(url)+path,data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','Cache-Control':'no-store'},method='POST')
    try:
        with opener.open(req,timeout=10) as r:
            data=r.read(8193)
            if len(data)>8192:raise ValueError('Oversized response')
            result=json.loads(data)
    except (OSError,ValueError) as e:raise RuntimeError('Relay service request failed; check trusted origin and fresh ticket') from None
    if not isinstance(result,dict):raise ValueError('Invalid relay response')
    return result
def redeem(url,ticket,role,ca=None):
    if role not in ('host','viewer'):raise ValueError('Invalid relay role')
    r=request(url,'/v1/claim',ticket,{'role':role},ca)
    if r.get('role')!=role or not valid_token(r.get('key')) or not isinstance(r.get('session'),str) or not SESSION.fullmatch(r['session']) or type(r.get('expires_in')) is not int or not 10<=r['expires_in']<=7200:raise ValueError('Invalid allocation response')
    remote=r.get('endpoint')
    if not isinstance(remote,str):raise ValueError('Invalid endpoint')
    h,p=address(remote)
    if not p or not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',h):raise ValueError('Invalid relay endpoint')
    return remote,{'role':role,'key':r['key']},r['expires_in']
def account_ticket(url,token,host,viewer,role,native,key,ca=None):
    import subprocess
    pair={'host':host,'viewer':viewer}
    if role not in ('host','viewer') or not valid_token(host) or not valid_token(viewer) or host==viewer:raise ValueError('Invalid registered device pair')
    sid=''
    if role=='viewer':
        rows=request(url,'/v1/account/list',token,pair,ca).get('sessions')
        if not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],str) or not SESSION.fullmatch(rows[0]):raise ValueError('No unique pending invitation for this device pair')
        sid=rows[0]
    challenge=request(url,'/v1/account/challenge',token,{**pair,'role':role,'session':sid},ca).get('nonce')
    if not valid_token(challenge):raise ValueError('Invalid challenge')
    result=subprocess.run([native,'--sign-relay-challenge','--key',key,'--challenge',challenge],capture_output=True,text=True,check=True,timeout=10)
    signature=result.stdout.strip()
    if not re.fullmatch(r'[a-f0-9]{16,256}',signature):raise ValueError('Invalid device signature')
    result=request(url,'/v1/account/prove',token,{'nonce':challenge,'signature':signature},ca)
    if result.get('role')!=role or not valid_token(result.get('ticket')) or not isinstance(result.get('session'),str) or not SESSION.fullmatch(result['session']) or role=='viewer' and result['session']!=sid:raise ValueError('Invalid role ticket')
    return result['ticket']
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--service',required=True);p.add_argument('--ca')
    sub=p.add_subparsers(dest='action',required=True)
    a=sub.add_parser('allocate');a.add_argument('--ttl',type=int,default=900)
    r=sub.add_parser('revoke');r.add_argument('session')
    args=p.parse_args();token=os.environ.get('CONFLUENCE_RELAY_ADMIN')
    path,body=('/v1/allocate',{'ttl':args.ttl}) if args.action=='allocate' else ('/v1/revoke',{'session':args.session})
    # Intentional operator output; never automatically log or share these tickets.
    print(json.dumps(request(args.service,path,token,body,args.ca),indent=2))
if __name__=='__main__':main()
