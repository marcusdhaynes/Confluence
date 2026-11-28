"""Bounded video decoding for the experimental integrated viewer."""
import queue
import subprocess
import threading
import struct
from codec import MAX_FRAME, codec_format

MAX_WIDTH, MAX_HEIGHT = 960, 540

def read_exact(stream, size):
    out=bytearray()
    while len(out)<size:
        data=stream.read(size-len(out))
        if not data: raise EOFError('Truncated video frame')
        out.extend(data)
    return bytes(out)

def ppm_frames(stream,max_width=MAX_WIDTH,max_height=MAX_HEIGHT):
    # FFmpeg's PPM encoder emits P6, one dimensions line and maxval 255.
    while True:
        magic=stream.readline(16)
        if not magic: return
        if magic!=b'P6\n': raise ValueError('Invalid PPM header')
        dims=stream.readline(64).split()
        if len(dims)!=2: raise ValueError('Invalid video dimensions')
        w,h=map(int,dims)
        if not 1<=w<=max_width or not 1<=h<=max_height: raise ValueError('Video dimensions exceed viewer bounds')
        if stream.readline(16)!=b'255\n': raise ValueError('Unsupported PPM format')
        yield w,h,read_exact(stream,w*h*3)

def decode_command(fmt,max_width=MAX_WIDTH,max_height=MAX_HEIGHT,backend='no',verbose=False):
    if fmt not in ('h264','mjpeg'): raise ValueError('Unsupported video format')
    if backend not in ('no','d3d11va','dxva2','cuda','qsv','vaapi','videotoolbox','vulkan'):raise ValueError('Unsupported decoder backend')
    if not 1<=max_width<=1920 or not 1<=max_height<=1080:raise ValueError('Invalid decoder dimensions')
    hardware=[] if backend=='no' else ['-hwaccel',backend]
    return ['ffmpeg','-nostdin','-hide_banner','-loglevel','verbose' if verbose else 'error','-threads','1',
            '-flags','low_delay','-probesize','32','-analyzeduration','0',*hardware,'-f',fmt,'-i','pipe:0',
            '-an','-vf',f'scale={max_width}:{max_height}:force_original_aspect_ratio=decrease',
            '-c:v','ppm','-threads','1','-flush_packets','1','-f','image2pipe','pipe:1']

def fit_rect(canvas_w,canvas_h,frame_w,frame_h):
    scale=min(canvas_w/frame_w,canvas_h/frame_h,1)
    w=max(1,int(frame_w*scale));h=max(1,int(frame_h*scale))
    return (canvas_w-w)//2,(canvas_h-h)//2,w,h

def map_pointer(x,y,rect):
    left,top,w,h=rect
    if not (left<=x<left+w and top<=y<top+h): return None
    return round((x-left)/max(1,w-1)*65535),round((y-top)/max(1,h-1)*65535)

def stream(native, publish, done,max_width=MAX_WIDTH,max_height=MAX_HEIGHT):
    decoder=None
    reader=None
    errors=[]
    def read_video():
        try:
            for frame in ppm_frames(decoder.stdout,max_width,max_height):
                if done.is_set(): break
                publish(frame)
        except Exception as e:
            errors.append(e)
        finally:
            if decoder.poll() is None and errors: decoder.terminate()
    try:
        fmt=None
        while not done.is_set():
            first=native.stdout.read(1)
            if not first: break
            size,=struct.unpack('>I',first+read_exact(native.stdout,3))
            if not 0<size<=MAX_FRAME: raise ValueError('Invalid encoded frame size')
            frame=read_exact(native.stdout,size)
            current=codec_format(frame)
            if decoder is None:
                fmt=current
                decoder=subprocess.Popen(decode_command(fmt,max_width,max_height),stdin=subprocess.PIPE,stdout=subprocess.PIPE)
                reader=threading.Thread(target=read_video,daemon=True);reader.start()
            if current!=fmt: raise ValueError('Codec changed during session')
            decoder.stdin.write(frame);decoder.stdin.flush()
        if decoder is not None:
            decoder.stdin.close()
            if reader:reader.join(timeout=3)
            if errors:raise errors[0]
    finally:
        if decoder is not None:
            if decoder.poll() is None:decoder.terminate()
            try:decoder.wait(timeout=2)
            except subprocess.TimeoutExpired:decoder.kill();decoder.wait()
            if reader:reader.join(timeout=1)
