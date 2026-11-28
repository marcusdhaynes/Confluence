"""Bounded control-viewer decode supervisor. All transport units are independent."""
import io
import os
import platform
import queue
import struct
import subprocess
import sys
import threading
import time
from codec import MAX_FRAME,codec_format
from viewer import decode_command,ppm_frames,read_exact

BACKENDS={'Windows':('d3d11va','cuda','qsv','dxva2'),
          'Linux':('vaapi','cuda','qsv'),
          'Darwin':('videotoolbox',)}
ALIASES={'nvdec':'cuda'}
SUPPORTED={'d3d11va','dxva2','cuda','qsv','vaapi','videotoolbox','vulkan'}
MAX_START=3.0
MAX_STALL=2.0

def candidates(request,fmt,system=None,machine=None):
    if fmt!='h264' or request=='no':return ('no',)
    if request in ('auto-safe','auto-copy'):
        os_name=system or platform.system()
        arch=(machine or platform.machine()).lower()
        if os_name=='Linux' and arch in ('arm64','aarch64','armv7l'):return ('v4l2m2m','no')
        return (*BACKENDS.get(os_name,()),'no')
    backend=ALIASES.get(request,request)
    if backend not in SUPPORTED:raise ValueError('Unsupported hardware decoder')
    return (backend,'no')

class Latest:
    def __init__(self):
        self.q=queue.Queue(maxsize=1);self.dropped=0
    def put(self,value):
        try:self.q.put_nowait(value)
        except queue.Full:
            try:self.q.get_nowait();self.dropped+=1
            except queue.Empty:pass
            self.q.put_nowait(value)
    def get(self,timeout=.1):return self.q.get(timeout=timeout)
    def empty(self):return self.q.empty()

def probe(backend,fmt,frame,w,h):
    # Explicit hwaccel and actual stream bytes, not a codec-list check.
    # Require hardware-format evidence in FFmpeg's diagnostic output; otherwise
    # don't label a silently software-decoded probe as accelerated.
    try:
        result=subprocess.run(decode_command(fmt,w,h,backend,verbose=True),
                              input=frame,capture_output=True,timeout=MAX_START)
        if result.returncode:return False
        decoded=list(ppm_frames(io.BytesIO(result.stdout),w,h))
        log=result.stderr.decode(errors='replace').lower()
        evidence={
            'd3d11va':('format d3d11 chosen','format d3d11va_vld chosen'),
            'dxva2':('format dxva2_vld chosen',),
            'cuda':('format cuda chosen',),
            'qsv':('format qsv chosen',),
            'vaapi':('format vaapi chosen',),
            'videotoolbox':('format videotoolbox_vld chosen','format videotoolbox chosen'),
            'vulkan':('format vulkan chosen',),
            'v4l2m2m':('using device /dev/video','using device /dev/media'),
        }
        return len(decoded)==1 and any(s in log for s in evidence.get(backend,()))
    except (OSError,ValueError,EOFError,subprocess.SubprocessError):return False

def choose(request,fmt,frame,w,h,test=probe,system=None,done=None):
    for backend in candidates(request,fmt,system):
        if done and done.is_set():return 'no'
        if backend=='no' or test(backend,fmt,frame,w,h):return backend
    return 'no'

class Decoder:
    def __init__(self,fmt,backend,w,h,publish):
        self.backend=backend;self.mail=Latest();self.stop=threading.Event()
        self.finish=threading.Event();self.error=None;self.written=0;self.output=0
        self.started=time.monotonic();self.last_output=self.started;self.last_input=self.started
        self.proc=subprocess.Popen(decode_command(fmt,w,h,backend),stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
        def write():
            try:
                while not self.stop.is_set():
                    try:frame=self.mail.get(.05)
                    except queue.Empty:
                        if self.finish.is_set():break
                        continue
                    data=memoryview(frame)
                    while data and not self.stop.is_set():
                        n=self.proc.stdin.write(data)
                        if not n:raise BrokenPipeError()
                        data=data[n:]
                    if not data:self.written+=1
                if not self.stop.is_set():self.proc.stdin.close()
            except (OSError,ValueError) as e:
                if not self.stop.is_set():self.error=e
        def read():
            try:
                for frame in ppm_frames(self.proc.stdout,w,h):
                    if self.stop.is_set():break
                    self.output+=1;self.last_output=time.monotonic();publish(frame)
            except (OSError,ValueError,EOFError) as e:
                if not self.stop.is_set():self.error=e
        self.writer=threading.Thread(target=write,daemon=True);self.reader=threading.Thread(target=read,daemon=True)
        self.writer.start();self.reader.start()
    def push(self,frame):
        self.last_input=time.monotonic();self.mail.put(frame)
    def unhealthy(self,now):
        return (self.error is not None or self.proc.poll() is not None or
                (now-self.last_input<.5 and now-self.last_output>MAX_STALL and now-self.started>MAX_STALL))
    def close(self,drain=False):
        if drain:
            self.finish.set()
            try:self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:pass
            self.reader.join(timeout=.5)
        self.stop.set()
        if self.proc.poll() is None:
            self.proc.terminate()
            try:self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait(timeout=2)
        self.writer.join(timeout=2);self.reader.join(timeout=2)
        for pipe,thread in ((self.proc.stdin,self.writer),(self.proc.stdout,self.reader)):
            if not thread.is_alive() and not pipe.closed:pipe.close()
        if self.writer.is_alive() or self.reader.is_alive():raise RuntimeError('Decoder workers did not stop')

def stream(native,publish,done,request='auto-safe',max_width=1920,max_height=1080,on_backend=None,audio=None):
    incoming=Latest();eof=threading.Event();errors=[];decoder=None;fmt=None
    last=None;backend='no';fallback=False;received=0;decoded=0;discarded=0
    def read_native():
        try:
            from av_stream import packets
            for frame in packets(native.stdout,audio):
                if done.is_set():break
                incoming.put(frame)
        except (OSError,ValueError,EOFError) as e:
            if not done.is_set():errors.append(e)
        finally:eof.set()
    reader=threading.Thread(target=read_native,daemon=True);reader.start()
    def announce(mode):
        print('Control decode backend: '+mode+' (copy-back RGB; hardware probe is device-dependent)',file=sys.stderr,flush=True)
        if on_backend:on_backend(mode)
    try:
        while not done.is_set():
            if errors:raise errors[0]
            try:frame=incoming.get(.05)
            except queue.Empty:frame=None
            if frame is not None:
                received+=1;current=codec_format(frame)
                if fmt is not None and current!=fmt:raise ValueError('Codec changed during session')
                fmt=current;last=frame
                if decoder is None:
                    backend=choose(request,fmt,frame,max_width,max_height,done=done)
                    if done.is_set():break
                    # Probe time can be substantial: discard the old sample and
                    # start from the newest independent access unit available.
                    try:last=incoming.get(.001)
                    except queue.Empty:pass
                    if codec_format(last)!=fmt:raise ValueError('Codec changed during probe')
                    try:decoder=Decoder(fmt,backend,max_width,max_height,publish)
                    except OSError:
                        if backend=='no':raise
                        backend='no';fallback=True
                        decoder=Decoder(fmt,backend,max_width,max_height,publish)
                    announce(backend);decoder.push(last)
                else:decoder.push(frame)
            if decoder and decoder.unhealthy(time.monotonic()) and not (eof.is_set() and incoming.empty()):
                if backend=='no' or fallback:raise RuntimeError('Software decoder stopped consuming video')
                decoded+=decoder.output;discarded+=decoder.mail.dropped
                decoder.close();backend='no';fallback=True
                print('Control hardware decoder failed; switching to CPU on a fresh independent frame',file=sys.stderr,flush=True)
                decoder=Decoder(fmt,backend,max_width,max_height,publish);announce(backend)
                # Never replay old queued frames across backend change.
            if eof.is_set() and incoming.empty():break
        if errors:raise errors[0]
    finally:
        if decoder:
            decoder.close(drain=eof.is_set() and not done.is_set() and not errors)
            decoded+=decoder.output;discarded+=decoder.mail.dropped
        print('Control decode summary: decoded=%d dropped_encoded=%d'%(decoded,incoming.dropped+discarded),file=sys.stderr,flush=True)
