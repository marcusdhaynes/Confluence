"""Single-pair self-hosted UDP relay; inner QUIC remains end-to-end encrypted.

Keys are separate from the host pairing token and certificate. No arbitrary target
addresses, no anonymous forwarding, no multi-tenant service, no driver dependency.
"""
import argparse
import hashlib
import hmac
import json
import os
import pathlib
import secrets
import select
import socket
import struct
import time
import threading
from punch import Rendezvous,DirectPath

MAGIC=b'CFR2'
HEADER=struct.Struct('>4sBQ')
TAG=32
MAX_INNER=1472
MAX_WIRE=HEADER.size+TAG+MAX_INNER
ROLES={'host':1,'viewer':2}
HEARTBEAT=2.0
PEER_IDLE=15.0

def encode(key,role,seq,payload=b'',down=False):
    if role not in (1,2) or not 0<seq<2**64 or len(payload)>MAX_INNER:
        raise ValueError('Invalid relay packet')
    body=HEADER.pack(MAGIC,role,seq)+payload
    return body+hmac.digest(key,(b'D' if down else b'U')+body,'sha256')

def decode(key,wire,role,down=False):
    if not HEADER.size+TAG<=len(wire)<=MAX_WIRE:return None
    magic,r,seq=HEADER.unpack_from(wire)
    if magic!=MAGIC or r!=role or seq==0:return None
    body=wire[:-TAG]
    if not hmac.compare_digest(wire[-TAG:],hmac.digest(key,(b'D' if down else b'U')+body,'sha256')):return None
    return seq,body[HEADER.size:]

class Budget:
    def __init__(self,mbps,pps=12000,clock=time.monotonic):
        self.clock=clock;self.rate=mbps*1_000_000/8;self.pps=pps
        self.bytes=self.rate*.1;self.packets=pps*.1;self.last=clock()
    def admit(self,n):
        now=self.clock();dt=max(0,now-self.last);self.last=now
        self.bytes=min(self.rate*.1,self.bytes+dt*self.rate)
        self.packets=min(self.pps*.1,self.packets+dt*self.pps)
        if self.bytes<n or self.packets<1:return False
        self.bytes-=n;self.packets-=1;return True

class ReplayWindow:
    """Bounded replay bitmap accepts ordinary UDP reordering exactly once."""
    WIDTH=128
    MASK=(1<<WIDTH)-1
    def __init__(self):
        self.high=0;self.bits=0
    def admit(self,seq):
        if seq<=0:return False
        if seq>self.high:
            shift=seq-self.high
            self.bits=1 if shift>=self.WIDTH else ((self.bits<<shift)|1)&self.MASK
            self.high=seq
            return True
        delta=self.high-seq
        if delta>=self.WIDTH or self.bits&(1<<delta):return False
        self.bits|=1<<delta
        return True

class Peer:
    def __init__(self,key,mbps):
        self.key=key;self.replay=ReplayWindow();self.out=0;self.address=None;self.seen=0;self.budget=Budget(mbps)

class Relay:
    def __init__(self,host_key,viewer_key,mbps=30,clock=time.monotonic):
        if len(host_key)!=32 or len(viewer_key)!=32 or host_key==viewer_key:raise ValueError('Distinct 256-bit keys required')
        self.clock=clock;self.peers={1:Peer(host_key,mbps),2:Peer(viewer_key,mbps)}
    def receive(self,wire,source):
        if len(wire)<HEADER.size+TAG or len(wire)>MAX_WIRE:return None
        role=wire[4];peer=self.peers.get(role)
        if peer is None:return None
        decoded=decode(peer.key,wire,role)
        if decoded is None:return None
        seq,payload=decoded
        newest=seq>peer.replay.high
        if not peer.replay.admit(seq):return None
        # Late packets may be forwarded but cannot move the current route backward.
        if newest:peer.address=source;peer.seen=self.clock()
        elif source!=peer.address:return None
        if not payload:return None
        other=self.peers[3-role]
        if other.address is None or self.clock()-other.seen>PEER_IDLE:return None
        if not peer.budget.admit(len(wire)):return None
        other.out+=1
        return other.address,encode(other.key,3-role,other.out,payload,down=True)

def address(value):
    host,sep,port=value.rpartition(':')
    if not sep or not host or not port.isdecimal() or not 0<=int(port)<=65535:raise argparse.ArgumentTypeError('Use IPv4 host:port')
    return host,int(port)

def resolved(addr):
    return socket.gethostbyname(addr[0]),addr[1]

def local(addr):
    ip,port=resolved(addr)
    if ip!='127.0.0.1':raise ValueError('Local QUIC socket must bind to 127.0.0.1')
    return ip,port

def write_private(path,value):
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as out:json.dump(value,out);out.write('\n')

def generate(directory,punch=False):
    root=pathlib.Path(directory);root.mkdir(mode=0o700,parents=False,exist_ok=False)
    host=secrets.token_hex(32);viewer=secrets.token_hex(32)
    peer=secrets.token_hex(32) if punch else None
    write_private(root/'relay.json',{'host':host,'viewer':viewer,**({'punch':True} if punch else {})})
    write_private(root/'host.json',{'role':'host','key':host,**({'peer_key':peer} if punch else {})})
    write_private(root/'viewer.json',{'role':'viewer','key':viewer,**({'peer_key':peer} if punch else {})})

def read_config(path):
    if isinstance(path,dict):return dict(path)
    with open(path,encoding='utf-8') as f:
        data=f.read(4097)
    if len(data)>4096:raise ValueError('Invalid config size')
    return json.loads(data)

def key(value):
    k=bytes.fromhex(value)
    if len(k)!=32:raise ValueError('Expected 256-bit key')
    return k

def server(bind,config,mbps,lifetime):
    cfg=read_config(config);relay=Relay(key(cfg['host']),key(cfg['viewer']),mbps)
    rendezvous=Rendezvous(relay.peers) if cfg.get('punch') is True else None
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.bind(bind);sock.settimeout(.5)
        print('RELAY LISTENING %s:%d'%sock.getsockname(),flush=True)
        end=time.monotonic()+lifetime
        while time.monotonic()<end:
            try:wire,source=sock.recvfrom(MAX_WIRE+1)
            except socket.timeout:continue
            except ConnectionResetError:continue
            result=rendezvous.receive(wire,source) if rendezvous and wire.startswith(b'CFN1') else relay.receive(wire,source)
            if result:
                dest,packet=result
                try:sock.sendto(packet,dest)
                except OSError:pass

def adapter(bind,remote,config,target=None,lifetime=7200,stop_event=None,on_ready=None,enable_punch=True,on_route=None):
    cfg=read_config(config);role=ROLES[cfg['role']];secret=key(cfg['key'])
    if (role==1)!=(target is not None):raise ValueError('Host requires --target; viewer must not supply one')
    bind=local(bind);remote=resolved(remote)
    if remote[1]==0:raise ValueError('Relay port must be nonzero')
    peer=local(target) if target else None
    if peer and peer[1]==0:raise ValueError('Host target port must be nonzero')
    direct=DirectPath(role,secret,key(cfg['peer_key']),ReplayWindow) if enable_punch and 'peer_key' in cfg else None
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as inside,socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as outside:
        inside.bind(bind);outside.bind(('0.0.0.0',0))
        inside.setblocking(False);outside.setblocking(False)
        if on_ready:on_ready(inside.getsockname())
        else:print('ADAPTER LISTENING %s:%d'%inside.getsockname(),flush=True)
        seq=0;replay=ReplayWindow();next_beat=0;end=time.monotonic()+lifetime;route=None
        def sendto(payload,dest):
            try:outside.sendto(payload,dest);return True
            except OSError:return False
        def send(payload):
            nonlocal seq
            seq+=1
            sendto(encode(secret,role,seq,payload),remote)
        while time.monotonic()<end and not (stop_event and stop_event.is_set()):
            now=time.monotonic()
            if now>=next_beat:
                send(b'');next_beat=now+HEARTBEAT
            if direct:
                direct.tick(sendto,remote)
                selected='peer-to-peer' if direct.usable() else 'relay'
                if selected!=route:
                    route=selected
                    if on_route:on_route(route)
            ready,_,_=select.select([inside,outside],[],[],min(.25,max(0,next_beat-now)))
            for sock in ready:
                try:
                    if sock is inside:
                        payload,source=inside.recvfrom(MAX_INNER+1)
                        if not payload or len(payload)>MAX_INNER or source[0]!='127.0.0.1':continue
                        if peer is None:peer=source
                        if source==peer and not (direct and direct.transmit(payload,sendto)):send(payload)
                    else:
                        wire,source=outside.recvfrom(MAX_WIRE+8)
                        if source!=remote:
                            if direct:
                                reply,payload=direct.receive(wire,source)
                                if reply:sendto(reply,source)
                                if peer and payload:inside.sendto(payload,peer)
                            continue
                        if direct and wire.startswith(b'CFN1'):direct.offer(wire);continue
                        decoded=decode(secret,wire,role,down=True)
                        if decoded is None:continue
                        number,payload=decoded
                        if not replay.admit(number):continue
                        if peer and payload:inside.sendto(payload,peer)
                except OSError:continue

class LocalAdapter:
    """Own one fresh local adapter for the lifetime of a single media session."""
    def __init__(self,remote,config,role,target=None,enable_punch=True,lifetime=7200):
        cfg=read_config(config)
        if cfg.get('role')!=role:raise ValueError('Relay configuration has the wrong role')
        key(cfg['key'])
        self.remote=address(remote);self.config=config;self.target=address(target) if target else None
        if not self.remote[1]:raise ValueError('Relay port must be nonzero')
        self.stop=threading.Event();self.ready=threading.Event();self.error=None;self.local_address=None;self.route='relay';self.enable_punch=enable_punch;self.lifetime=lifetime
        self.thread=threading.Thread(target=self.run,daemon=True)
    def run(self):
        def ready(addr):
            self.local_address='%s:%d'%addr;self.ready.set()
        def route(value):self.route=value
        try:adapter(('127.0.0.1',0),self.remote,self.config,self.target,lifetime=self.lifetime,stop_event=self.stop,on_ready=ready,enable_punch=self.enable_punch,on_route=route)
        except Exception:self.error=RuntimeError('Relay adapter could not start or stopped unexpectedly')
        finally:self.ready.set()
    def __enter__(self):
        self.thread.start()
        if not self.ready.wait(8) or not self.local_address or self.error:
            self.close();raise RuntimeError('Relay adapter startup failed')
        return self
    def close(self):
        self.stop.set()
        if self.thread.is_alive():self.thread.join(timeout=2)
    def __exit__(self,*exc):self.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='mode',required=True)
    gen=sub.add_parser('generate');gen.add_argument('directory');gen.add_argument('--punch',action='store_true',help='Opt in to authenticated peer rendezvous; desktop adapters only')
    serve=sub.add_parser('serve');serve.add_argument('--bind',type=address,required=True);serve.add_argument('--config',required=True);serve.add_argument('--mbps',type=int,choices=range(1,101),default=30);serve.add_argument('--lifetime',type=int,default=7200)
    client=sub.add_parser('adapter');client.add_argument('--bind',type=address,required=True);client.add_argument('--relay',type=address,required=True);client.add_argument('--config',required=True);client.add_argument('--target',type=address);client.add_argument('--lifetime',type=int,default=7200)
    args=parser.parse_args()
    if args.mode=='generate':generate(args.directory,args.punch);return
    if not 10<=args.lifetime<=86400:parser.error('Lifetime must be 10–86400 seconds')
    if args.mode=='serve':server(args.bind,args.config,args.mbps,args.lifetime)
    else:adapter(args.bind,args.relay,args.config,args.target,args.lifetime)

if __name__=='__main__':main()
