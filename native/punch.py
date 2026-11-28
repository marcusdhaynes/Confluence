"""Opt-in single-pair authenticated UDP rendezvous; no router changes."""
import hmac,ipaddress,secrets,socket,struct,time
HEADER=struct.Struct('>4sBBQ')
TAG=32
MAX_INNER=1472
QUERY,CANDIDATE,PROBE,ACK,DATA=range(1,6)
LEASE=3.
def wire(key,magic,kind,role,seq,payload=b''):
    if role not in (1,2) or not 0<seq<2**64 or len(payload)>MAX_INNER:raise ValueError('Invalid packet')
    b=HEADER.pack(magic,kind,role,seq)+payload
    return b+hmac.digest(key,b,'sha256')
def parse(key,packet,magic,role):
    if not HEADER.size+TAG<=len(packet)<=HEADER.size+TAG+MAX_INNER:return None
    m,k,r,n=HEADER.unpack_from(packet)
    if m!=magic or r!=role or n==0:return None
    if not hmac.compare_digest(packet[-TAG:],hmac.digest(key,packet[:-TAG],'sha256')):return None
    return k,n,packet[HEADER.size:-TAG]
def endpoint(addr):
    ip=ipaddress.IPv4Address(addr[0]);port=addr[1]
    if ip.is_unspecified or ip.is_multicast or ip.is_reserved or not 1<=port<=65535:raise ValueError('Invalid observed endpoint')
    return ip.packed+struct.pack('>H',port)
def unpack_endpoint(raw):
    if len(raw)!=6:raise ValueError('Invalid endpoint')
    addr=(socket.inet_ntoa(raw[:4]),struct.unpack('>H',raw[4:])[0]);endpoint(addr);return addr
class Rendezvous:
    def __init__(self,peers,clock=time.monotonic):
        self.peers=peers;self.clock=clock;self.queries={1:(0,0,None),2:(0,0,None)};self.out={1:0,2:0}
    def receive(self,packet,source):
        if len(packet)<HEADER.size+TAG:return None
        role=packet[5];peer=self.peers.get(role)
        if peer is None:return None
        msg=parse(peer.key,packet,b'CFN1',role)
        if msg is None:return None
        kind,seq,nonce=msg;now=self.clock();prior,at,_=self.queries[role]
        if kind!=QUERY or len(nonce)!=16 or source!=peer.address or now-peer.seen>LEASE or seq<=prior or prior and now-at<.2:return None
        self.queries[role]=(seq,now,source)
        other=self.peers[3-role];_,seen,observed=self.queries[3-role]
        if observed is None or other.address!=observed or now-seen>LEASE or now-other.seen>LEASE:return None
        try:target=endpoint(observed)
        except ValueError:return None
        self.out[role]+=1
        return source,wire(peer.key,b'CFN1',CANDIDATE,role,self.out[role],nonce+target)
class DirectPath:
    def __init__(self,role,relay_key,peer_key,replay_factory,clock=time.monotonic):
        self.role=role;self.relay_key=relay_key;self.peer_key=peer_key;self.clock=clock
        self.query_seq=0;self.send_seq=0;self.server_seq=0;self.replay=replay_factory()
        self.query_nonce=secrets.token_bytes(16);self.challenge=secrets.token_bytes(16)
        self.candidate=None;self.announced=-100.;self.ack=-100.;self.next_query=0.;self.next_probe=0.
    def usable(self):
        now=self.clock()
        return self.candidate is not None and now-self.announced<LEASE and now-self.ack<2.
    def query(self):
        self.query_seq+=1
        return wire(self.relay_key,b'CFN1',QUERY,self.role,self.query_seq,self.query_nonce)
    def direct(self,kind,payload):
        self.send_seq+=1
        return wire(self.peer_key,b'CFP1',kind,self.role,self.send_seq,payload)
    def offer(self,packet):
        msg=parse(self.relay_key,packet,b'CFN1',self.role)
        if msg is None:return False
        kind,seq,payload=msg
        if kind!=CANDIDATE or seq<=self.server_seq or len(payload)!=22 or payload[:16]!=self.query_nonce:return False
        try:addr=unpack_endpoint(payload[16:])
        except ValueError:return False
        self.server_seq=seq
        if addr!=self.candidate:
            self.candidate=addr;self.challenge=secrets.token_bytes(16);self.ack=-100.;self.next_probe=0.
        self.announced=self.clock();return True
    def receive(self,packet,source):
        if source!=self.candidate or self.clock()-self.announced>=LEASE:return None,None
        msg=parse(self.peer_key,packet,b'CFP1',3-self.role)
        if msg is None:return None,None
        kind,seq,payload=msg
        if kind in (PROBE,ACK) and len(payload)!=16 or kind==DATA and not payload or kind not in (PROBE,ACK,DATA):return None,None
        if not self.replay.admit(seq):return None,None
        if kind==PROBE:return self.direct(ACK,payload),None
        if kind==ACK:
            if hmac.compare_digest(payload,self.challenge):self.ack=self.clock()
            return None,None
        return None,payload
    def tick(self,send,remote):
        now=self.clock()
        if now>=self.next_query:
            send(self.query(),remote);self.next_query=now+.5
        if self.candidate is not None and now-self.announced<LEASE and now>=self.next_probe:
            self.challenge=secrets.token_bytes(16)
            send(self.direct(PROBE,self.challenge),self.candidate);self.next_probe=now+.5
    def transmit(self,payload,send):
        return self.usable() and send(self.direct(DATA,payload),self.candidate)
