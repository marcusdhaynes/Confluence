"""Timestamp-preserving optional CPU decoder and common playout timeline."""
import queue
import threading
import time
import subprocess
import sys
from fractions import Fraction
from codec import codec_format
from decode_pipeline import Latest
from av_stream import packets
from sync import unpack_video,unpack_audio,TimedQueue,AUDIO_QUEUE_LIMIT
from audio import Opus,PCM_BYTES,RATE,terminate

class VideoDecoder:
    def __init__(self,fmt,max_width=1920,max_height=1080):
        import av
        self.av=av;self.codec=av.CodecContext.create(fmt,'r')
        self.codec.thread_count=1
        self.codec.options={'flags':'low_delay','max_pixels':'8294400'}
        self.w=max_width;self.h=max_height;self.pending=set()
    def decode(self,at,body):
        packet=self.av.Packet(body);packet.pts=at;packet.dts=at;packet.time_base=Fraction(1,1000000)
        self.pending.add(at)
        if len(self.pending)>16:raise RuntimeError('Timestamp decoder backlog exceeded')
        for frame in self.codec.decode(packet):
            if frame.pts not in self.pending:raise RuntimeError('Decoded frame has no matching source timestamp')
            pts=frame.pts;self.pending.remove(pts)
            if not 0<frame.width<=3840 or not 0<frame.height<=2160:raise ValueError('Video dimensions exceed bounds')
            scale=min(1,self.w/frame.width,self.h/frame.height)
            w=max(1,int(frame.width*scale));h=max(1,int(frame.height*scale))
            rgb=frame.reformat(width=w,height=h,format='rgb24')
            plane=rgb.planes[0];raw=bytes(plane);stride=plane.line_size
            yield pts,(w,h,b''.join(raw[y*stride:y*stride+w*3] for y in range(h)))

def stream(native,publish,done,timeline,audio,max_size=(1920,1080)):
    incoming=Latest();eof=threading.Event();errors=[];decoder=None;fmt=None
    def receive():
        try:
            for body in packets(native.stdout,audio):
                if done.is_set():break
                at,frame=unpack_video(body);timeline.observe(at,'video');incoming.put((at,frame))
        except Exception as e:errors.append(e)
        finally:eof.set()
    thread=threading.Thread(target=receive,daemon=True);thread.start()
    try:
        while not done.is_set():
            if errors:raise errors[0]
            try:at,frame=incoming.get(.05)
            except queue.Empty:
                if eof.is_set():break
                continue
            current=codec_format(frame)
            if decoder is None:fmt=current;decoder=VideoDecoder(fmt,*max_size)
            if current!=fmt:raise ValueError('Codec changed during synchronized session')
            for item in decoder.decode(at,frame):publish(item)
        if errors:raise errors[0]
    finally:
        print('Timestamp decoder dropped encoded frames: '+str(incoming.dropped),file=sys.stderr,flush=True)

class TimedPlayback:
    def __init__(self,lib,volume,timeline):
        self.lib=lib;self.timeline=timeline;self.queue=TimedQueue(AUDIO_QUEUE_LIMIT)
        self.codec=Opus(lib);self.done=threading.Event();self.error=None;self.video_at=0.;self.lock=threading.Lock()
        try:self.proc=subprocess.Popen(['ffplay','-hide_banner','-loglevel','error','-nodisp','-autoexit','-volume',str(volume),'-f','s16le','-ar',str(RATE),'-ac','2','-i','pipe:0'],stdin=subprocess.PIPE,bufsize=0)
        except Exception:self.codec.close();raise
        def run():
            deadline=time.monotonic();last=None;miss=0
            try:
                while not self.done.is_set():
                    now=time.monotonic()
                    with self.lock:live=now-self.video_at<.5
                    item=self.queue.pop(self.timeline,now,late=.080) if live else None
                    if not live:self.queue.clear()
                    pcm=bytes(PCM_BYTES)
                    if item:
                        _,(seq,body)=item
                        if last is None or seq!=last+1 or miss>3:
                            self.codec.close();self.codec=Opus(self.lib)
                        pcm=self.codec.decode(body);last=seq;miss=0
                    elif live and last is not None and miss<3:
                        pcm=self.codec.decode();miss+=1
                    else:last=None;miss=0
                    data=memoryview(pcm)
                    while data and not self.done.is_set():
                        n=self.proc.stdin.write(data)
                        if not n:raise BrokenPipeError()
                        data=data[n:]
                    deadline+=.020;now=time.monotonic()
                    if deadline<now-.040:deadline=now
                    self.done.wait(max(0,deadline-now))
            except Exception as e:
                if not self.done.is_set():self.error=e
        self.thread=threading.Thread(target=run,daemon=True);self.thread.start()
    def video_presented(self):
        with self.lock:self.video_at=time.monotonic()
    def push(self,body):
        if self.error:raise RuntimeError('Timed audio output failed') from self.error
        at,seq,payload=unpack_audio(body);self.timeline.observe(at,'audio');self.queue.push(at,(seq,payload))
    def close(self):
        self.done.set();terminate(self.proc);self.thread.join(timeout=3)
        if not self.thread.is_alive():self.proc.stdin.close();self.codec.close()
