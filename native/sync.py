"""Opt-in timestamped A/V preview. Host monotonic stamps are not wall clock."""
import collections
import struct
import threading
import time
from codec import MAX_FRAME
from audio import MAX_BODY,unpack

VIDEO=b'CFV2'
AUDIO=b'CFA2'
STAMP=struct.Struct('>Q')
# 12 frames covers 200 ms at 60 FPS; 12 audio packets cover 240 ms.
VIDEO_QUEUE_LIMIT=12
AUDIO_QUEUE_LIMIT=12
def stamp():return time.monotonic_ns()//1000

def pack_video(body,at):
    if not 0<at<2**63 or not 0<len(body)<=MAX_FRAME-12:raise ValueError('Invalid timestamped video')
    return VIDEO+STAMP.pack(at)+body
def unpack_video(body):
    if not 12<len(body)<=MAX_FRAME or body[:4]!=VIDEO:raise ValueError('Both peers must enable timestamped A/V')
    at,=STAMP.unpack_from(body,4)
    if not 0<at<2**63:raise ValueError('Invalid video timestamp')
    return at,body[12:]
def pack_audio(body,at):
    unpack(body)
    if not 0<at<2**63 or len(body)>MAX_BODY-12:raise ValueError('Invalid timestamped audio')
    return body[:8]+AUDIO+STAMP.pack(at)+body[8:]
def unpack_audio(body):
    seq,_=unpack(body)
    if len(body)<=20 or body[8:12]!=AUDIO:raise ValueError('Both peers must enable timestamped A/V')
    at,=STAMP.unpack_from(body,12)
    if not 0<at<2**63:raise ValueError('Invalid audio timestamp')
    return at,seq,body[20:]

class Timeline:
    """Estimate an arrival-relative host clock; bounded offset slew and delay."""
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.lock=threading.Lock();self.samples=collections.deque(maxlen=512)
        self.offset=None;self.delay=.080;self.last=None;self.jitter=0.;self.tracks={}
    def observe(self,at,track,now=None):
        now=self.clock() if now is None else now
        remote=at/1e6;sample=now-remote
        with self.lock:
            prev=self.tracks.get(track)
            if prev and at<=prev[0]:return
            if prev:
                deviation=abs((now-prev[1])-(at-prev[0])/1e6)
                self.jitter=.95*self.jitter+.05*min(.25,deviation)
            self.tracks[track]=(at,now)
            self.samples.append((now,sample))
            while self.samples and now-self.samples[0][0]>5:self.samples.popleft()
            target=min(v for _,v in self.samples)
            if self.offset is None:self.offset=target
            dt=max(0,min(1,now-(self.last if self.last is not None else now)))
            self.offset+=max(-.010*dt,min(.010*dt,target-self.offset))
            desired=max(.060,min(.160,.060+4*self.jitter))
            self.delay+=max(-.020*dt,min(.060*dt,desired-self.delay))
            self.last=now
    def due(self,at):
        with self.lock:
            if self.offset is None:return float('inf')
            return at/1e6+self.offset+self.delay

class TimedQueue:
    """Bounded timestamp-ordered queue; video chooses latest due, audio oldest due."""
    def __init__(self,limit=8):
        self.limit=limit;self.items={};self.lock=threading.Lock();self.dropped=0;self.last=0
    def push(self,at,value):
        with self.lock:
            if at<=self.last or at in self.items:return
            self.items[at]=value
            while len(self.items)>self.limit:del self.items[min(self.items)];self.dropped+=1
    def pop(self,timeline,now,latest=False,late=.080):
        with self.lock:
            for at in sorted(self.items):
                if timeline.due(at)<now-late:
                    del self.items[at];self.last=max(self.last,at);self.dropped+=1
            ready=[at for at in self.items if timeline.due(at)<=now]
            if not ready:return None
            at=max(ready) if latest else min(ready)
            value=self.items.pop(at)
            for older in list(self.items):
                if older<at:del self.items[older];self.dropped+=1
            self.last=at
            return at,value
    def clear(self):
        with self.lock:
            self.items.clear()
