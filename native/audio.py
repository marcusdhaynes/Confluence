"""Opt-in 48 kHz stereo Opus datagrams and bounded playout."""
import ctypes as C
import ctypes.util
import os
import platform
import struct
import subprocess
import threading
import time
import queue
from array import array
import sys

RATE=48000
SAMPLES=960
PCM_BYTES=SAMPLES*2*2
FLAG=0x80000000
MAX_BODY=1000

def audio_command(source,device=None,system=None):
    system=system or platform.system()
    if source=='synthetic':
        args=['-re','-f','lavfi','-i','sine=frequency=440:sample_rate=48000']
    elif source=='system' and system=='Linux' and device:
        args=['-f','pulse','-i',device]
    elif source=='system' and system=='Windows' and device:
        args=['-f','dshow','-i','audio='+device]
    elif source=='system' and system=='Darwin' and device and device.isdecimal():
        args=['-f','avfoundation','-i',':'+device]
    else:
        raise ValueError('Choose an explicit system loopback/monitor device, or synthetic audio')
    return ['ffmpeg','-nostdin','-hide_banner','-loglevel','error',*args,
            '-vn','-ac','2','-ar',str(RATE),'-f','s16le','pipe:1']

def load_opus(path=None):
    if path:
        if not os.path.isabs(path):raise ValueError('Use an absolute trusted libopus path')
        lib=C.CDLL(path)
    else:
        if platform.system()=='Windows':raise ValueError('Supply --opus-library with an absolute trusted DLL path')
        name=ctypes.util.find_library('opus')
        if not name:raise RuntimeError('libopus is required')
        lib=C.CDLL(name)
    for name,typ,args in [
      ('opus_encoder_create',C.c_void_p,[C.c_int32,C.c_int,C.c_int,C.POINTER(C.c_int)]),
      ('opus_decoder_create',C.c_void_p,[C.c_int32,C.c_int,C.POINTER(C.c_int)]),
      ('opus_encode',C.c_int32,[C.c_void_p,C.POINTER(C.c_int16),C.c_int,C.POINTER(C.c_ubyte),C.c_int32]),
      ('opus_decode',C.c_int,[C.c_void_p,C.POINTER(C.c_ubyte),C.c_int32,C.POINTER(C.c_int16),C.c_int,C.c_int]),
      ('opus_encoder_destroy',None,[C.c_void_p]),('opus_decoder_destroy',None,[C.c_void_p])]:
        fn=getattr(lib,name);fn.restype=typ;fn.argtypes=args
    lib.opus_encoder_ctl.restype=C.c_int
    lib.opus_encoder_ctl.argtypes=[C.c_void_p,C.c_int]
    return lib

class Opus:
    def __init__(self,lib,encode=False,bitrate=64000):
        self.lib=lib;self.encoding=encode;err=C.c_int()
        if encode:
            if not 24000<=bitrate<=128000:raise ValueError('Audio bitrate must be 24–128 kbps')
            self.state=lib.opus_encoder_create(RATE,2,2049,C.byref(err))
        else:self.state=lib.opus_decoder_create(RATE,2,C.byref(err))
        if not self.state or err.value:
            self.close();raise RuntimeError('Opus initialization failed')
        if encode and lib.opus_encoder_ctl(self.state,4002,C.c_int(bitrate))!=0:
            self.close();raise RuntimeError('Opus bitrate configuration failed')
    def close(self):
        if self.state:
            (self.lib.opus_encoder_destroy if self.encoding else self.lib.opus_decoder_destroy)(self.state)
            self.state=None
    def encode(self,pcm):
        if len(pcm)!=PCM_BYTES:raise ValueError('Expected 20 ms stereo PCM')
        values=array('h');values.frombytes(pcm)
        if sys.byteorder!='little':values.byteswap()
        data=(C.c_int16*(SAMPLES*2))(*values)
        out=(C.c_ubyte*(MAX_BODY-8))()
        n=self.lib.opus_encode(self.state,data,SAMPLES,out,len(out))
        if n<=0:raise RuntimeError('Opus encode failed')
        return bytes(out[:n])
    def decode(self,packet=None):
        if packet is not None and not 0<len(packet)<=MAX_BODY-8:raise ValueError('Invalid Opus packet')
        data=(C.c_ubyte*len(packet)).from_buffer_copy(packet) if packet else None
        out=(C.c_int16*(SAMPLES*2))()
        n=self.lib.opus_decode(self.state,data,len(packet or b''),out,SAMPLES,0)
        if n!=SAMPLES:raise ValueError('Expected 20 ms Opus audio')
        values=array('h',out)
        if sys.byteorder!='little':values.byteswap()
        return values.tobytes()

def pack(seq,packet):
    if not 0<seq<2**64 or not 0<len(packet)<=MAX_BODY-8:raise ValueError('Invalid audio packet')
    return struct.pack('>Q',seq)+packet

def unpack(body):
    if not 8<len(body)<=MAX_BODY:raise ValueError('Invalid audio body')
    seq,=struct.unpack('>Q',body[:8])
    if not seq:raise ValueError('Invalid audio sequence')
    return seq,body[8:]

class Jitter:
    """Reorder a few packets, bound backlog, and stop concealment on stalls."""
    def __init__(self):
        self.pending={};self.next=None;self.misses=0;self.started=False;self.highest=0;self.discontinuity=False;self.trimmed=0
    def push(self,seq,packet):
        if self.next is not None and seq<self.next:return
        if self.next is not None and seq>=self.next+8:
            self.pending.clear();self.next=None;self.started=False;self.misses=0;self.discontinuity=True
        if self.next is None and self.highest and seq+8<self.highest:return
        self.highest=max(self.highest,seq)
        if len(self.pending)>=8 and seq not in self.pending:
            oldest=min(self.pending)
            if seq<=oldest:return
            del self.pending[oldest]
        self.pending.setdefault(seq,packet)
    def trim(self,target=3):
        """Drop a contiguous stale prefix when audio backlog exceeds five packets."""
        if len(self.pending)<=5:return False
        keep=sorted(self.pending)[-target:]
        removed=len(self.pending)-len(keep)
        self.pending={s:self.pending[s] for s in keep};self.next=None
        self.started=False;self.misses=0;self.trimmed+=removed;self.discontinuity=True
        return True
    def pop(self):
        if not self.started:
            if len(self.pending)<3:return 'idle',None
            self.next=min(self.pending);self.started=True
        seq=self.next;self.next+=1
        packet=self.pending.pop(seq,None)
        if packet is not None:self.misses=0;return 'packet',packet
        self.misses+=1
        if self.misses>=4:
            self.started=False;self.next=None;self.pending.clear();self.misses=0
            return 'reset',None
        return 'loss',None

def terminate(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:proc.wait(timeout=2)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()

class Capture:
    def __init__(self,lib,command,bitrate,write):
        self.codec=Opus(lib,True,bitrate);self.proc=None;self.done=threading.Event();self.error=None
        try:self.proc=subprocess.Popen(command,stdout=subprocess.PIPE,bufsize=0)
        except Exception:self.codec.close();raise
        def run():
            seq=0
            try:
                while not self.done.is_set():
                    pcm=bytearray()
                    while len(pcm)<PCM_BYTES:
                        part=self.proc.stdout.read(PCM_BYTES-len(pcm))
                        if not part:raise EOFError('Audio capture ended')
                        pcm.extend(part)
                    seq+=1;write(pack(seq,self.codec.encode(pcm)))
            except Exception as e:
                if not self.done.is_set():self.error=e
        self.thread=threading.Thread(target=run,daemon=True);self.thread.start()
    def close(self):
        self.done.set();terminate(self.proc);self.thread.join(timeout=3)
        if not self.thread.is_alive():
            self.proc.stdout.close();self.codec.close()

class Playback:
    def __init__(self,lib,volume=100,gate_video=False):
        if not 0<=volume<=100:raise ValueError('Audio volume must be 0–100')
        self.lib=lib;self.codec=Opus(lib);self.queue=queue.Queue(maxsize=8)
        self.done=threading.Event();self.error=None;self.proc=None
        self.gate_video=gate_video;self.video_at=0.;self.lock=threading.Lock();self.trimmed=0
        try:
            self.proc=subprocess.Popen(['ffplay','-hide_banner','-loglevel','error','-nodisp',
              '-autoexit','-volume',str(volume),'-f','s16le','-ar',str(RATE),'-ac','2','-i','pipe:0'],
              stdin=subprocess.PIPE,bufsize=0)
        except Exception:self.codec.close();raise
        def run():
            jitter=Jitter();deadline=time.monotonic();was_live=False
            try:
                while not self.done.is_set():
                    while True:
                        try:seq,packet=self.queue.get_nowait();jitter.push(seq,packet)
                        except queue.Empty:break
                    with self.lock:live=not self.gate_video or time.monotonic()-self.video_at<.5
                    if not live:
                        if was_live or jitter.pending:jitter=Jitter();jitter.discontinuity=True
                        kind,packet='idle',None
                    else:
                        jitter.trim();self.trimmed+=jitter.trimmed;jitter.trimmed=0
                        kind,packet=jitter.pop()
                    was_live=live
                    if kind=='reset' or jitter.discontinuity:
                        jitter.discontinuity=False
                        self.codec.close();self.codec=Opus(self.lib)
                    pcm=self.codec.decode(packet) if kind in ('packet','loss') else bytes(PCM_BYTES)
                    data=memoryview(pcm)
                    while data and not self.done.is_set():
                        n=self.proc.stdin.write(data)
                        if not n:raise BrokenPipeError('Audio output closed')
                        data=data[n:]
                    deadline+=.02
                    now=time.monotonic()
                    if deadline<now-.04:deadline=now
                    self.done.wait(max(0,deadline-now))
            except Exception as e:
                if not self.done.is_set():self.error=e
        self.thread=threading.Thread(target=run,daemon=True);self.thread.start()
    def video_presented(self):
        with self.lock:self.video_at=time.monotonic()
    def push(self,body):
        if self.error:raise RuntimeError('Audio playback failed') from self.error
        item=unpack(body)
        with self.lock:
            if self.gate_video and time.monotonic()-self.video_at>=.5:return
        try:self.queue.put_nowait(item)
        except queue.Full:
            try:self.queue.get_nowait()
            except queue.Empty:pass
            self.queue.put_nowait(item)
    def close(self):
        self.done.set();terminate(self.proc);self.thread.join(timeout=3)
        if not self.thread.is_alive():
            self.proc.stdin.close();self.codec.close()
