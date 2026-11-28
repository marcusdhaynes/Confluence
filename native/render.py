"""Optional GPU video output with a bounded latest-frame mailbox.

All supported transport frames are independently decodable. Old queued frames
may therefore be dropped without breaking the next H.264 IDR or JPEG.
"""
import queue
import shutil
import subprocess
import threading
import time
import sys

RENDERERS=('auto','gpu','software','legacy')
HWDEC=('auto-safe','no','d3d11va','dxva2','nvdec','vaapi','videotoolbox','vulkan','qsv','auto-copy')
FORMATS={'h264':'h264','mjpeg':'mjpeg'}

def command(renderer,fmt,fps=60,hwdec='auto-safe',fullscreen=False,headless=False):
    if fmt not in FORMATS or renderer not in ('gpu','software','legacy'):
        raise ValueError('Unsupported renderer or codec')
    if hwdec not in HWDEC or not 1<=fps<=60:raise ValueError('Invalid decoder or FPS')
    if renderer=='legacy':
        if headless:raise ValueError('Headless legacy playback is not supported')
        return ['ffplay','-hide_banner','-loglevel','warning','-flags','low_delay',
                '-probesize','32768','-analyzeduration','0','-f',fmt,'-i','pipe:0',
                '-an','-framedrop','-window_title','Confluence']+(['-fs'] if fullscreen else [])
    return ['mpv','--no-config','--load-scripts=no','--profile=low-latency',
            '--vo='+('null' if headless else 'gpu'),
            '--hwdec='+('no' if renderer=='software' or headless else hwdec),
            '--hwdec-software-fallback=yes','--no-audio','--no-sub','--no-osc',
            '--no-terminal','--input-default-bindings=yes','--cache=no',
            '--demuxer=lavf','--demuxer-lavf-format='+FORMATS[fmt],
            '--demuxer-lavf-probesize=32768','--demuxer-lavf-analyzeduration=0.1',
            '--demuxer-lavf-o=framerate='+str(fps),
            '--framedrop=vo','--title=Confluence']+(['--fullscreen'] if fullscreen else [])+['--','-']

def choose(request,which=shutil.which):
    if request not in RENDERERS:raise ValueError('Unknown renderer')
    if request=='auto':
        if which('mpv'):return 'gpu'
        if which('ffplay'):return 'legacy'
    elif which('ffplay' if request=='legacy' else 'mpv'):return request
    raise RuntimeError('Install mpv for GPU/software decoding or ffplay for legacy playback')

class Mailbox:
    def __init__(self):
        self.q=queue.Queue(maxsize=1);self.dropped=0
    def put(self,frame):
        try:self.q.put_nowait(frame)
        except queue.Full:
            try:self.q.get_nowait();self.dropped+=1
            except queue.Empty:pass
            self.q.put_nowait(frame)
    def get(self,timeout):return self.q.get(timeout=timeout)

def stop_process(proc):
    if proc is None:return
    if proc.poll() is None:
        proc.terminate()
        try:proc.wait(timeout=2)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=2)

class Renderer:
    """Dedicated pipe writer; a stalled renderer cannot block QUIC/audio reads."""
    def __init__(self,renderer,fmt,fps=60,hwdec='auto-safe',fullscreen=False,spawn=subprocess.Popen,clock=time.monotonic):
        self.renderer=renderer;self.fmt=fmt;self.fps=fps;self.hwdec=hwdec;self.fullscreen=fullscreen
        self.spawn=spawn;self.clock=clock;self.mail=Mailbox();self.done=threading.Event()
        self.error=None;self.closed=False;self.proc=None;self.written=0;self.started=clock()
        self.lock=threading.Lock();self.last_progress=clock();self.writing=False
        try:self._launch(renderer)
        except OSError:
            if renderer=='legacy' or not shutil.which('ffplay'):raise
            self._launch('legacy')
        self.thread=threading.Thread(target=self._write,daemon=True);self.thread.start()
    def _launch(self,mode):
        self.proc=self.spawn(command(mode,self.fmt,self.fps,self.hwdec,self.fullscreen),
                             stdin=subprocess.PIPE,bufsize=0)
        self.renderer=mode;self.started=self.clock()
        print('Video renderer: '+mode+' (hardware decode is driver-dependent)',file=sys.stderr,flush=True)
    def _write(self):
        try:
            while not self.done.is_set():
                try:frame=self.mail.get(.1)
                except queue.Empty:
                    if self.proc.poll() is not None:
                        if not self._restart():break
                    continue
                if self.proc.poll() is not None and not self._restart():break
                with self.lock:self.writing=True;self.last_progress=self.clock()
                try:
                    # Unbuffered pipe writes can be short, including on Windows.
                    data=memoryview(frame)
                    while data and not self.done.is_set():
                        n=self.proc.stdin.write(data)
                        if not n:raise BrokenPipeError('Video renderer pipe closed')
                        data=data[n:]
                    self.written+=1
                except (BrokenPipeError,OSError,ValueError):
                    if self.done.is_set():break
                    if not self._restart():break
                finally:
                    with self.lock:self.writing=False;self.last_progress=self.clock()
        except Exception as e:self.error=e
        finally:self.closed=True
    def _restart(self):
        if self.done.is_set():return False
        code=self.proc.poll()
        if code==0:return False  # user closed player
        stop_process(self.proc)
        if self.proc.stdin:self.proc.stdin.close()
        if self.done.is_set():return False
        # mpv handles decoder failure internally. If the GPU output itself
        # fails, use the proven ffplay path on a fresh independent frame.
        if self.renderer!='legacy' and shutil.which('ffplay'):
            self._launch('legacy');return True
        self.error=RuntimeError('Video renderer exited unexpectedly');return False
    def push(self,frame):
        if self.error:raise self.error
        if self.closed:return False
        with self.lock:stalled=self.writing and self.clock()-self.last_progress>2
        if stalled:
            self.error=RuntimeError('Video renderer stopped consuming frames')
            self.done.set();stop_process(self.proc);raise self.error
        self.mail.put(frame);return True
    def close(self):
        self.done.set();stop_process(self.proc);self.thread.join(timeout=3)
        if not self.thread.is_alive() and self.proc.stdin:self.proc.stdin.close()
