"""Repeatable synthetic native QUIC transport benchmark (not display latency)."""
import argparse
import dataclasses
import hashlib
import heapq
import json
import math
import os
import pathlib
import platform
import queue
import random
import select
import socket
import statistics
import struct
import subprocess
import tempfile
import threading
import time

ROOT=pathlib.Path(__file__).resolve().parent
DEFAULT_NATIVE=ROOT/'target'/'release'/('confluence-native-probe.exe' if os.name=='nt' else 'confluence-native-probe')
MAX_PENDING=4096
MAX_QUEUE_SECONDS=.250
HEADER=struct.Struct('>QQ')

@dataclasses.dataclass(frozen=True)
class Scenario:
    name:str
    delay_ms:float=0
    jitter_ms:float=0
    loss:float=0
    mbps:float=100
    burst_every:int=0
    burst_length:int=0
    blackout:bool=False
    fps:int=30
    frame_bytes:int=10000

SCENARIOS=(
    Scenario('clean'),
    Scenario('wan',20,5,0,20),
    Scenario('loss-1pct',15,5,.01,20),
    Scenario('loss-3pct',15,8,.03,20),
    Scenario('loss-5pct',25,12,.05,10),
    Scenario('loss-10pct',25,15,.10,10),
    Scenario('loss-20pct',25,15,.20,10),
    Scenario('bursts',10,5,0,20,100,4),
    Scenario('constrained',40,15,.01,2),
    Scenario('very-low-bandwidth',60,20,.01,.5,fps=10,frame_bytes=2500),
    Scenario('blackout',15,3,0,20,blackout=True),
)

class Shaper:
    """Independent directional serialization clocks, deterministic loss and bounded delay."""
    def __init__(self,scenario,seed):
        self.s=scenario;self.rng=random.Random(seed);self.available=[0.,0.]
        self.received=[0,0];self.random_drops=0;self.burst_drops=0;self.queue_drops=0;self.blackout_drops=0
        self.sent_bytes=[0,0];self.sent_packets=[0,0]
    def schedule(self,now,direction,data,blackout=False):
        self.received[direction]+=1
        s=self.s
        if blackout:self.blackout_drops+=1;return None
        if s.burst_every and (self.received[direction]-1)%s.burst_every<s.burst_length:
            self.burst_drops+=1;return None
        if self.rng.random()<s.loss:self.random_drops+=1;return None
        start=max(now,self.available[direction])
        end=start+(len(data)+28)*8/(s.mbps*1e6)
        if end-now>MAX_QUEUE_SECONDS:self.queue_drops+=1;return None
        self.available[direction]=end
        delay=max(0,s.delay_ms+self.rng.uniform(-s.jitter_ms,s.jitter_ms))/1000
        return end+delay

class Proxy:
    def __init__(self,server,scenario,seed):
        self.server=server;self.client=None;self.shape=Shaper(scenario,seed);self.pending=[];self.seq=0
        self.done=threading.Event();self.blackout=threading.Event();self.error=None
        self.sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);self.sock.bind(('127.0.0.1',0));self.sock.setblocking(False)
        self.address='127.0.0.1:'+str(self.sock.getsockname()[1])
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def run(self):
        try:
            while not self.done.is_set():
                now=time.monotonic()
                if self.blackout.is_set():
                    self.shape.blackout_drops+=len(self.pending);self.pending.clear()
                while self.pending and self.pending[0][0]<=now:
                    _,_,direction,dest,packet=heapq.heappop(self.pending)
                    if self.blackout.is_set():self.shape.blackout_drops+=1;continue
                    try:self.sock.sendto(packet,dest)
                    except BlockingIOError:self.shape.queue_drops+=1;continue
                    self.shape.sent_bytes[direction]+=len(packet)+28
                    self.shape.sent_packets[direction]+=1
                wait=min(.005,max(0,self.pending[0][0]-now)) if self.pending else .005
                ready,_,_=select.select([self.sock],[],[],wait)
                if not ready:continue
                for _ in range(64):
                    try:data,source=self.sock.recvfrom(65535)
                    except BlockingIOError:break
                    direction=0 if source==self.server else 1
                    if direction==1:self.client=source
                    dest=self.client if direction==0 else self.server
                    due=self.shape.schedule(time.monotonic(),direction,data,self.blackout.is_set())
                    if due is None or dest is None:continue
                    if len(self.pending)>=MAX_PENDING:self.shape.queue_drops+=1;continue
                    self.seq+=1;heapq.heappush(self.pending,(due,self.seq,direction,dest,data))
        except Exception as e:
            if not self.done.is_set():self.error=str(e)
    def close(self):
        self.done.set();self.thread.join(timeout=2);self.sock.close()

def exact(stream,n):
    out=bytearray()
    while len(out)<n:
        part=stream.read(n-len(out))
        if not part:raise EOFError()
        out.extend(part)
    return bytes(out)

def percentiles(values):
    if not values:return {'p50':None,'p95':None,'p99':None,'max':None}
    values=sorted(values)
    def at(p):return round(values[max(0,math.ceil(len(values)*p)-1)],3)
    return {'p50':at(.50),'p95':at(.95),'p99':at(.99),'max':round(values[-1],3)}

def proc_sample(pid):
    # Linux-only CPU tick and current RSS measurements. No invented data on other OSes.
    try:
        statline=pathlib.Path('/proc',str(pid),'stat').read_text()
        parts=statline.rsplit(')',1)[1].split()
        ticks=int(parts[11])+int(parts[12])
        rss=int(parts[21])*os.sysconf('SC_PAGE_SIZE')
        return ticks/os.sysconf('SC_CLK_TCK'),rss
    except (OSError,ValueError,IndexError,AttributeError):return None

def benchmark(native,scenario,seconds,seed):
    procs=[];threads=[];done=threading.Event();logs=queue.Queue(maxsize=512);received=[];errors=[];proxy=None
    sent=0;start=None;end=None;restored=None;submitted={};max_rss={};cpu_first={};cpu_last={}
    def thread(fn):
        t=threading.Thread(target=fn,daemon=True);threads.append(t);t.start()
    def spawn(args,**kw):
        p=subprocess.Popen(args,bufsize=0,**kw);procs.append(p);return p
    def log_reader(p,side):
        for raw in p.stderr:
            line=raw.decode(errors='replace').strip()
            try:logs.put_nowait((side,line))
            except queue.Full:pass
    def wait_log(side,prefix,timeout):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            try:s,line=logs.get(timeout=min(.25,max(.01,deadline-time.monotonic())))
            except queue.Empty:continue
            if s==side and line.startswith(prefix):return line[len(prefix):]
        raise RuntimeError(side+' did not report '+prefix.strip())
    with tempfile.TemporaryDirectory(prefix='confluence-benchmark-') as td:
        cert=str(pathlib.Path(td)/'cert.der');key=str(pathlib.Path(td)/'key.der')
        subprocess.run([str(native),'--generate-identity','--cert',cert,'--key',key],check=True,capture_output=True,timeout=10)
        try:
            host=spawn([str(native),'--host','--recover','--bind','127.0.0.1:0','--cert',cert,'--key',key],stdin=subprocess.PIPE,stderr=subprocess.PIPE,stdout=subprocess.DEVNULL)
            thread(lambda:log_reader(host,'host'))
            address=wait_log('host','LISTENING ',10)
            token=wait_log('host','PAIRING TOKEN ',5)
            ip,port=address.rsplit(':',1)
            proxy=Proxy((ip,int(port)),scenario,seed)
            began=time.monotonic()
            viewer=spawn([str(native),'--view','--recover','--address',proxy.address,'--trust-cert',cert],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=dict(os.environ,CONFLUENCE_TOKEN=token))
            thread(lambda:log_reader(viewer,'viewer'))
            wait_log('viewer','CONNECTED securely',20)
            connect_ms=(time.monotonic()-began)*1000
            padding=random.Random(seed).randbytes(scenario.frame_bytes-HEADER.size)
            def receiver():
                try:
                    while not done.is_set():
                        size,=struct.unpack('>I',exact(viewer.stdout,4))
                        if size!=scenario.frame_bytes:raise ValueError('Unexpected payload length')
                        body=exact(viewer.stdout,size)
                        now=time.monotonic_ns()
                        seq,stamp=HEADER.unpack_from(body)
                        if body[HEADER.size:]!=padding:raise ValueError('Payload corruption')
                        received.append((seq,stamp,now))
                except EOFError:pass
                except Exception as e:errors.append(str(e))
            thread(receiver)
            start=time.monotonic();end=start+seconds+(19 if scenario.blackout else 0)  # seven seconds offline plus a full recovery observation window
            blackout_at=start+seconds/2
            restore_at=blackout_at+7
            def capture():
                nonlocal sent
                interval=1/scenario.fps;deadline=start;seq=0
                try:
                    while not done.is_set() and time.monotonic()<end:
                        wait=deadline-time.monotonic()
                        if wait>0:done.wait(wait)
                        if done.is_set() or time.monotonic()>=end:break
                        seq+=1;stamp=time.monotonic_ns()
                        body=HEADER.pack(seq,stamp)+padding
                        # Remember every complete submitted frame; write may be partial.
                        data=memoryview(struct.pack('>I',len(body))+body)
                        while data:
                            n=host.stdin.write(data)
                            if not n:raise BrokenPipeError()
                            data=data[n:]
                        submitted[seq]=stamp;sent=seq
                        deadline=max(deadline+interval,time.monotonic())
                except (OSError,ValueError) as e:
                    if not done.is_set():errors.append('capture: '+str(e))
            thread(capture)
            capture_thread=threads[-1]
            while time.monotonic()<end+.8:
                now=time.monotonic()
                if scenario.blackout:
                    if blackout_at<=now<restore_at:proxy.blackout.set()
                    elif now>=restore_at and restored is None:
                        proxy.blackout.clear();restored=now
                for role,p in [('host',host),('viewer',viewer)]:
                    sample=proc_sample(p.pid)
                    if sample:
                        cpu,rss=sample;cpu_first.setdefault(role,cpu);cpu_last[role]=cpu
                        max_rss[role]=max(max_rss.get(role,0),rss)
                if host.poll() is not None or viewer.poll() is not None:errors.append('Native process exited before measurement ended');break
                if proxy.error:errors.append(proxy.error);break
                if errors:break
                time.sleep(.05)
            done.set()
            capture_thread.join(timeout=1)
            if capture_thread.is_alive():raise RuntimeError('Capture submission remained blocked')
            if errors:raise RuntimeError('; '.join(errors))
            data=list(received)
            # Payload timestamps are local monotonic-clock stamps, not remote clocks.
            if any(seq not in submitted or submitted[seq]!=stamp or now<stamp for seq,stamp,now in data):
                raise RuntimeError('Invalid benchmark sequence or timestamp')
            seen=set();unique=[]
            for seq,stamp,now in data:
                if seq not in seen:unique.append((seq,stamp,now));seen.add(seq)
            elapsed=end-start
            lat=[(now-stamp)/1e6 for seq,stamp,now in unique]
            gaps=[(b[2]-a[2])/1e6 for a,b in zip(unique,unique[1:])]
            recovery=None
            if restored is not None:
                fresh=[now/1e9-restored for seq,stamp,now in unique if stamp/1e9>=restored and now/1e9>=restored]
                recovery=round(min(fresh)*1000,3) if fresh else None
            delivered=len(unique)
            shape=proxy.shape
            return {'scenario':dataclasses.asdict(scenario),'seed':seed,'measurement_seconds':elapsed,
                    'connection_ms':round(connect_ms,3),'submitted_frames':sent,'delivered_frames':delivered,
                    'delivery_pct':round(delivered*100/max(1,sent),3),'received_fps':round(delivered/elapsed,3),
                    'duplicate_frames':len(data)-delivered,'transport_latency_ms':percentiles(lat),
                    'arrival_gap_ms':percentiles(gaps),'gaps_over_250ms':sum(g>250 for g in gaps),
                    'recovery_after_blackout_ms':recovery,
                    'payload_mbps':round(delivered*scenario.frame_bytes*8/elapsed/1e6,3),
                    'proxy_forwarded_bytes_including_ip_udp':shape.sent_bytes,
                    'proxy_forwarded_packets':shape.sent_packets,
                    'proxy_drops':{'random':shape.random_drops,'burst':shape.burst_drops,'queue':shape.queue_drops,'blackout':shape.blackout_drops},
                    'native_peak_sampled_rss_bytes':max_rss or None,
                    'native_sampled_cpu_seconds':{r:round(cpu_last[r]-cpu_first[r],3) for r in cpu_last} or None}
        finally:
            done.set()
            for p in reversed(procs):
                if p.poll() is None:p.kill()
                p.wait(timeout=5)
            if proxy:proxy.close()
            for t in threads:t.join(timeout=2)
            for p in procs:
                for stream in (p.stdin,p.stdout,p.stderr):
                    if stream and not stream.closed:stream.close()

def gate(results):
    failures=[]
    for r in results:
        name=r['scenario']['name']
        if r['submitted_frames']<1:failures.append(name+': no submitted frames')
        if name=='clean':
            if r['delivery_pct']<90:failures.append('clean: below 90% delivered')
            p95=r['transport_latency_ms']['p95']
            if p95 is None or p95>250:failures.append('clean: p95 transport latency exceeds 250 ms')
        if name=='blackout' and (r['recovery_after_blackout_ms'] is None or r['recovery_after_blackout_ms']>12000):
            failures.append('blackout: no fresh recovery within 12 seconds')
    return failures

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--native',type=pathlib.Path,default=DEFAULT_NATIVE)
    p.add_argument('--suite',choices=['quick','full'],default='quick')
    p.add_argument('--seconds',type=float,default=8)
    p.add_argument('--seed',type=int,default=2718)
    p.add_argument('--output',type=pathlib.Path,required=True)
    p.add_argument('--gate',action='store_true')
    a=p.parse_args()
    if not a.native.is_file() or not 6<=a.seconds<=60:p.error('Built native executable and duration 6–60 seconds required')
    scenarios=SCENARIOS if a.suite=='full' else (SCENARIOS[0],SCENARIOS[1],SCENARIOS[4],SCENARIOS[8],SCENARIOS[-1])
    results=[];errors=[]
    for s in scenarios:
        try:
            r=benchmark(a.native.resolve(),s,a.seconds,a.seed);results.append(r)
            print(s.name,'delivery',r['delivery_pct'],'p95 transport',r['transport_latency_ms']['p95'],flush=True)
        except Exception as e:errors.append({'scenario':s.name,'error':str(e)});print(s.name,'FAILED',str(e),flush=True)
    report={'schema':1,'scope':'Synthetic same-machine capture-submission to reassembled stdout, not glass-to-glass or input-to-display',
            'environment':{'platform':platform.platform(),'machine':platform.machine(),'python':platform.python_version(),
                           'logical_cpus':os.cpu_count(),'native_sha256':hashlib.sha256(a.native.read_bytes()).hexdigest(),
                           'git_commit':os.environ.get('GITHUB_SHA')},
            'results':results,'errors':errors,'regression_gate_failures':gate(results)}
    with a.output.open('x',encoding='utf-8') as out:json.dump(report,out,indent=2,allow_nan=False);out.write('\n')
    if errors or (a.gate and report['regression_gate_failures']):raise SystemExit(1)
if __name__=='__main__':main()
