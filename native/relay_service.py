"""Bounded, operator-managed multi-session HTTPS/UDP relay preview.
No anonymous allocation, no shared session credentials, no arbitrary targets.
"""
import argparse,hashlib,hmac,http.server,json,os,re,secrets,socket,ssl,threading,time
from relay import Relay,MAX_WIRE,Budget

TOKEN=re.compile(r'[0-9a-f]{64}\Z')
SESSION=re.compile(r'[0-9a-f]{32}\Z')
def digest(token):
    return hashlib.sha256(token.encode('ascii')).digest()
def valid_token(value):
    return isinstance(value,str) and TOKEN.fullmatch(value) is not None

class Allocation:
    def __init__(self,sock,ttl,mbps,clock):
        self.sock=sock;self.clock=clock;self.expires=clock()+ttl
        self.keys={r:secrets.token_hex(32) for r in ('host','viewer')}
        self.relay=Relay(bytes.fromhex(self.keys['host']),bytes.fromhex(self.keys['viewer']),mbps,clock=clock)
        self.stop=threading.Event()
        # Ingress cap includes malformed traffic; bounded work and memory per allocation.
        self.ingress=Budget(mbps*4,pps=18000)
        self.thread=threading.Thread(target=self.run,daemon=True)
    def run(self):
        try:
            self.sock.settimeout(.25)
            while not self.stop.is_set() and self.clock()<self.expires:
                try:packet,source=self.sock.recvfrom(MAX_WIRE+1)
                except socket.timeout:continue
                except ConnectionResetError:continue
                if not self.ingress.admit(len(packet)):continue
                result=self.relay.receive(packet,source)
                if result and not self.stop.is_set() and self.clock()<self.expires:
                    try:self.sock.sendto(result[1],result[0])
                    except OSError:pass
        finally:self.sock.close()
    def close(self):
        self.stop.set()
        if self.thread.is_alive():self.thread.join(1)

class Allocator:
    def __init__(self,bind,advertise,first_port,capacity=8,mbps=10,clock=time.monotonic):
        if not 1<=capacity<=32 or not 1<=mbps<=30 or not 0<=first_port<=65535-capacity:raise ValueError('Invalid allocation limits')
        if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',advertise):raise ValueError('Invalid advertised hostname')
        self.bind=bind;self.advertise=advertise;self.first_port=first_port;self.capacity=capacity;self.mbps=mbps;self.clock=clock
        self.lock=threading.Lock();self.sessions={};self.tickets={};self.closed=False
    def _remove(self,sid):
        a=self.sessions.pop(sid,None)
        for k,v in list(self.tickets.items()):
            if v[0]==sid:del self.tickets[k]
        if a:a.close()
    def _purge(self):
        for sid,a in list(self.sessions.items()):
            if self.clock()>=a.expires or not a.thread.is_alive():self._remove(sid)
    def create(self,ttl,owner=None):
        if type(ttl) is not int or not 60<=ttl<=7200:raise ValueError('TTL must be 60–7200 seconds')
        with self.lock:
            self._purge()
            if self.closed or len(self.sessions)>=self.capacity or owner is not None and any(getattr(a,'owner',None)==owner for a in self.sessions.values()):raise OverflowError('Capacity reached')
            sock=None
            for port in range(self.first_port,self.first_port+self.capacity) if self.first_port else [0]:
                candidate=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
                try:candidate.bind((self.bind,port))
                except OSError:candidate.close();continue
                sock=candidate;break
            if sock is None:raise OverflowError('No available relay port')
            sid=secrets.token_hex(16);a=Allocation(sock,ttl,self.mbps,self.clock);a.owner=owner
            try:a.thread.start()
            except Exception:sock.close();raise
            self.sessions[sid]=a;result={'session':sid,'expires_in':ttl}
            for role in ('host','viewer'):
                token=secrets.token_hex(32);self.tickets[digest(token)]=(sid,role);result[role+'_ticket']=token
            return result
    def claim(self,token,role):
        if not valid_token(token) or role not in ('host','viewer'):return None
        with self.lock:
            self._purge()
            d=digest(token);entry=self.tickets.get(d)
            if entry is None or entry[1]!=role:return None
            sid,_=entry;a=self.sessions[sid];left=int(a.expires-self.clock())
            if left<10:return None
            # Atomic one-time redemption, role scoped. Failed/wrong role does not consume.
            port=a.sock.getsockname()[1];del self.tickets[d]
            return {'session':sid,'role':role,'key':a.keys[role],'endpoint':self.advertise+':'+str(port),'expires_in':left}
    def revoke(self,sid):
        if not isinstance(sid,str) or not SESSION.fullmatch(sid):raise ValueError('Invalid session')
        with self.lock:self._purge();found=sid in self.sessions;self._remove(sid);return found
    def close(self):
        with self.lock:
            self.closed=True
            for sid in list(self.sessions):self._remove(sid)

class Api(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    def log_message(self,*args):pass
    def send_json(self,status,body):
        data=json.dumps(body,separators=(',',':')).encode()
        self.send_response(status);self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store');self.send_header('Connection','close')
        self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def do_POST(self):
        self.close_connection=True
        try:
            length=self.headers.get_all('Content-Length',[])
            auth=self.headers.get_all('Authorization',[])
            if len(length)!=1 or not length[0].isascii() or not length[0].isdigit() or not 2<=int(length[0])<=1024 or self.headers.get('Transfer-Encoding') or len(auth)!=1 or not auth[0].startswith('Bearer '):
                return self.send_json(400,{'error':'invalid request'})
            token=auth[0][7:]
            if self.path.startswith('/v1/account/'):
                if self.server.accounts is None:return self.send_json(403,{'error':'account allocation disabled'})
                body=json.loads(self.rfile.read(int(length[0])))
                if not isinstance(body,dict):raise ValueError()
                return self.send_json(200,self.server.accounts.handle(self.path.rsplit('/',1)[1],token,body))
            if not valid_token(token):return self.send_json(403,{'error':'denied'})
            admin=hmac.compare_digest(digest(token),self.server.admin)
            if self.path in ('/v1/allocate','/v1/revoke') and not admin:return self.send_json(403,{'error':'denied'})
            raw=self.rfile.read(int(length[0]));body=json.loads(raw)
            if not isinstance(body,dict):raise ValueError()
            if self.path=='/v1/allocate':
                if set(body)!={'ttl'}:raise ValueError()
                return self.send_json(201,self.server.allocator.create(body['ttl']))
            if self.path=='/v1/claim':
                if set(body)!={'role'}:raise ValueError()
                result=self.server.allocator.claim(token,body['role'])
                return self.send_json(200,result) if result else self.send_json(403,{'error':'denied or expired'})
            if self.path=='/v1/revoke':
                if set(body)!={'session'}:raise ValueError()
                return self.send_json(200,{'revoked':self.server.allocator.revoke(body['session'])})
            return self.send_json(404,{'error':'unknown path'})
        except PermissionError:self.send_json(403,{'error':'denied or expired'})
        except OverflowError:self.send_json(503,{'error':'capacity reached'})
        except (ValueError,TypeError,UnicodeError):self.send_json(400,{'error':'invalid request'})
        except (OSError,TimeoutError):pass
    def do_GET(self):self.send_json(405,{'error':'POST required'})

class HttpsServer(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,addr,allocator,admin,context,accounts=None):
        if not valid_token(admin):raise ValueError('Set a random 64-character CONFLUENCE_RELAY_ADMIN')
        self.allocator=allocator;self.accounts=accounts;self.admin=digest(admin);self.context=context;self.slots=threading.BoundedSemaphore(8)
        super().__init__(addr,Api)
    def process_request(self,request,address):
        if not self.slots.acquire(False):self.shutdown_request(request);return
        try:super().process_request(request,address)
        except Exception:self.slots.release();self.shutdown_request(request);raise
    def process_request_thread(self,request,address):
        try:
            request.settimeout(5)
            with self.context.wrap_socket(request,server_side=True) as tls:
                self.finish_request(tls,address)
        except (OSError,ssl.SSLError):pass
        finally:self.shutdown_request(request);self.slots.release()
    def handle_error(self,*args):pass
    def server_close(self):
        super().server_close();self.allocator.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--https-bind',default='127.0.0.1');p.add_argument('--https-port',type=int,default=8443)
    p.add_argument('--udp-bind',default='127.0.0.1');p.add_argument('--advertise',required=True)
    p.add_argument('--first-port',type=int,default=42000);p.add_argument('--capacity',type=int,default=8);p.add_argument('--mbps',type=int,default=10)
    p.add_argument('--accounts',action='store_true',help='Enable same-account device-proof allocations');p.add_argument('--cert',required=True);p.add_argument('--key',required=True)
    a=p.parse_args();context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2;context.load_cert_chain(a.cert,a.key)
    allocator=Allocator(a.udp_bind,a.advertise,a.first_port,a.capacity,a.mbps)
    accounts=None
    if a.accounts:
        from relay_accounts import Accounts
        accounts=Accounts(allocator)
    with HttpsServer((a.https_bind,a.https_port),allocator,os.environ.get('CONFLUENCE_RELAY_ADMIN'),context,accounts) as server:
        print('Relay allocation HTTPS service ready (operator preview)',flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
if __name__=='__main__':main()
