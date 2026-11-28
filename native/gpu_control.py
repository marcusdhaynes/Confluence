"""SDL texture presentation and focused input for the native control client.

CPU-decoded RGB frames are uploaded once to a reusable SDL texture. There is
no global input hook, no automatic input arming, and no input replay on retry.
"""
import os
import queue
import threading
import time
from control import InputQueue,snapshot,impulse,key_code
from viewer import map_pointer
from decode_pipeline import stream

class DisplayUnavailable(RuntimeError):pass

def fit(window,frame):
    w,h=window;fw,fh=frame
    if min(w,h,fw,fh)<1:return None
    scale=min(w/fw,h/fh)
    rw,rh=max(1,int(fw*scale)),max(1,int(fh*scale))
    return ((w-rw)//2,(h-rh)//2,rw,rh)

def translate(name):
    aliases={'return':'Return','enter':'Return','backspace':'BackSpace','space':'space',
             'left shift':'Shift_L','right shift':'Shift_R','left ctrl':'Control_L','right ctrl':'Control_R',
             'left alt':'Alt_L','right alt':'Alt_R','page up':'Prior','page down':'Next',
             'caps lock':'Caps_Lock','numlock':'Num_Lock','scroll lock':'Scroll_Lock',
             '[':'bracketleft',']':'bracketright','\\':'backslash',';':'semicolon',
             "'":'apostrophe',',':'comma','.':'period','/':'slash','-':'minus','=':'equal','`':'grave'}
    return key_code(aliases.get(name,name.capitalize() if len(name)>1 else name))

class TextureDisplay:
    def __init__(self,accelerated=True,fullscreen=False,size=(1280,720)):
        os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT','1')
        import pygame as pg
        from pygame._sdl2.video import Window,Renderer,Texture
        self.pg=pg;self.Texture=Texture;self.window=None;self.renderer=None;self.texture=None;self.shape=None
        pg.display.init()
        try:
            self.window=Window('Confluence — Waiting for encrypted video',size=size,resizable=True)
            self.renderer=Renderer(self.window,accelerated=1 if accelerated else 0,vsync=False)
            self.renderer.draw_color=(12,20,30,255)
            if fullscreen:self.window.set_fullscreen(True)
            self.renderer.clear();self.renderer.present()
        except Exception:
            self.close();raise
    def frame(self,frame):
        w,h,rgb=frame
        surface=self.pg.image.frombuffer(rgb,(w,h),'RGB')
        if self.shape!=(w,h):
            self.texture=self.Texture(self.renderer,(w,h),streaming=True)
            self.shape=(w,h)
        self.texture.update(surface)
        return self.redraw()
    def redraw(self):
        if not self.texture:return None
        rect=fit(self.window.size,self.shape)
        if rect:
            self.renderer.clear();self.texture.draw(dstrect=self.pg.Rect(*rect));self.renderer.present()
        return rect
    def close(self):
        self.texture=None;self.renderer=None
        if self.window:self.window.destroy();self.window=None
        self.pg.display.quit()

def run(native,recover,extended,controller_index,accelerated=True,fullscreen=False,hwdec='auto-safe',audio_player=None,timeline=None,handheld=False,max_size=(1920,1080)):
    # Startup failure is safe to fall back from: no stream or input consumed yet.
    try:display=TextureDisplay(accelerated,fullscreen)
    except Exception as e:raise DisplayUnavailable('SDL accelerated display unavailable') from e
    pg=display.pg
    if timeline:
        from sync import TimedQueue,VIDEO_QUEUE_LIMIT
        timed_frames=TimedQueue(VIDEO_QUEUE_LIMIT)
    done=threading.Event();latest=queue.Queue(maxsize=1);inputs=InputQueue();events=queue.Queue(maxsize=32)
    keys={};buttons=0;pointer=None;rect=None
    granted=False;armed=False;relative=False;manual=False;unsafe=False;failed=False;displayed=False
    dx=dy=0;last_frame=0.;last_heartbeat=0.;last_pad=0.;pad_reader=pad_gate=None
    pad_generation=-1;back_down=False;back_ready=False
    try:
        if controller_index is not None:
            from gamepad import XInput,SDLController,FocusGate
            import platform
            pad_reader=SDLController(controller_index,local_back=handheld) if platform.system()=='Linux' else XInput(controller_index);pad_gate=FocusGate()
    except Exception:
        display.close();raise
    def notice(value):
        try:events.put_nowait(value)
        except queue.Full:done.set()
    def queue_input(data,critical=False):
        nonlocal unsafe
        if not inputs.put(data,critical):unsafe=True;done.set()
    def publish(critical=False):
        nonlocal dx,dy
        if not granted:return
        if armed and relative:
            queue_input(impulse(keys.values(),buttons,(dx,dy)),critical or bool(dx or dy));dx=dy=0
        else:queue_input(snapshot(keys.values() if armed else (),buttons if armed else 0,pointer if armed else None),critical)
    def release():
        nonlocal armed,relative,buttons,pointer,dx,dy,back_ready
        back_ready=False
        armed=False;relative=False;keys.clear();buttons=0;pointer=None;dx=dy=0
        pg.event.set_grab(False);pg.mouse.set_visible(True)
        publish(True)
        if pad_gate is not None:
            report=pad_gate.release()
            if granted:queue_input(report.encode(),True)
    def write():
        try:
            while not done.is_set():
                try:data=inputs.get(.1)
                except queue.Empty:continue
                native.stdin.write(data);native.stdin.flush()
        except (OSError,ValueError):notice('writer-failed');done.set()
    def stderr():
        for raw in native.stderr:
            line=raw.decode(errors='replace').strip()
            if line.startswith('INPUT '):notice(line)
    def receive():
        def frame(data):
            try:latest.put_nowait(data)
            except queue.Full:
                try:latest.get_nowait()
                except queue.Empty:pass
                latest.put_nowait(data)
        try:
            if timeline:
                from timed_view import stream as timed_stream
                timed_stream(native,lambda item:timed_frames.push(*item),done,timeline,audio_player.push,max_size=max_size)
            else:stream(native,frame,done,request=hwdec,max_width=max_size[0],max_height=max_size[1],on_backend=lambda mode:notice('decoder:'+mode),audio=audio_player.push if audio_player else None)
        except Exception:notice('decoder-failed')
        finally:done.set()
    threads=[threading.Thread(target=fn,daemon=True) for fn in (write,stderr,receive)]
    for t in threads:t.start()
    title='Confluence — '+('GPU display' if accelerated else 'SDL software display')
    try:
        while True:
            now=time.monotonic()
            while True:
                try:event=events.get_nowait()
                except queue.Empty:break
                if event=='INPUT GRANTED':granted=True;display.window.title=title+' | Click video to arm; F9 mouse; F10 controller; Esc release'
                elif event.startswith('INPUT DENIED'):release();granted=False;display.window.title=title+' | View only'
                elif event.startswith('decoder:'):
                    release();display.window.title=title+' | Decode: '+event.split(':',1)[1]+' | Click video to arm'
                elif event in ('writer-failed','decoder-failed'):failed=True;done.set()
            if done.is_set():break
            if timeline:
                due=timed_frames.pop(timeline,now,latest=True,late=.100);frame=due[1] if due else None
            else:
                try:frame=latest.get_nowait()
                except queue.Empty:frame=None
            if frame:
                rect=display.frame(frame);displayed=bool(rect);last_frame=now
                if displayed and audio_player:audio_player.video_presented()
            elif displayed and now-last_frame>1 and (armed or (pad_gate and pad_gate.armed)):
                release();display.window.title=title+' | Video stalled; click to rearm after recovery'
            for event in pg.event.get():
                kind=event.type
                if kind in (pg.QUIT,pg.WINDOWCLOSE):manual=True;done.set();break
                if kind in (pg.WINDOWFOCUSLOST,pg.WINDOWLEAVE,pg.WINDOWMINIMIZED):
                    release();continue
                if kind in (pg.WINDOWRESIZED,pg.WINDOWSIZECHANGED):
                    release();rect=display.redraw();continue
                if handheld and kind in (pg.KEYDOWN,pg.KEYUP) and event.key==pg.K_F12:
                    if kind==pg.KEYDOWN:manual=True;done.set();break
                    continue
                if kind==pg.KEYUP and event.key in (pg.K_F9,pg.K_F10,pg.K_F11):continue
                if kind in (pg.KEYDOWN,pg.KEYUP) and event.key==pg.K_ESCAPE:
                    if kind==pg.KEYDOWN:release()
                    continue
                if not granted or not displayed or now-last_frame>1 or not pg.key.get_focused():continue
                if kind==pg.MOUSEBUTTONDOWN and event.button in (1,2,3):
                    if not armed:
                        point=map_pointer(*event.pos,rect) if rect else None
                        if point is not None:armed=True;pointer=point;publish(True)
                        continue
                if not armed:continue
                if kind==pg.KEYDOWN and event.key in (pg.K_F9,pg.K_F10,pg.K_F11):
                    if event.key==pg.K_F9 and extended:
                        release();armed=True;relative=True;pg.event.set_grab(True);pg.mouse.set_visible(False)
                    elif event.key==pg.K_F10 and pad_gate:
                        pad_gate.arm()
                    elif event.key==pg.K_F11:
                        release()
                        if display.window.size==display.pg.display.get_desktop_sizes()[0]:display.window.set_windowed()
                        else:display.window.set_fullscreen(True)
                    continue
                if kind in (pg.KEYDOWN,pg.KEYUP):
                    code=translate(pg.key.name(event.key))
                    if kind==pg.KEYDOWN:
                        if code is not None and event.key not in keys:keys[event.key]=code;publish(True)
                    elif event.key in keys:keys.pop(event.key);publish(True)
                elif kind==pg.MOUSEMOTION:
                    if relative:
                        dx=max(-4096,min(4096,dx+event.rel[0]));dy=max(-4096,min(4096,dy+event.rel[1]))
                    else:
                        pointer=map_pointer(*event.pos,rect) if rect else None
                        if pointer is None and buttons:release()
                elif kind in (pg.MOUSEBUTTONDOWN,pg.MOUSEBUTTONUP) and event.button in (1,2,3):
                    if not relative:pointer=map_pointer(*event.pos,rect) if rect else None
                    if not relative and pointer is None:release();continue
                    if relative and (dx or dy):publish(True)
                    bit={1:1,3:2,2:4}[event.button]
                    buttons=buttons|bit if kind==pg.MOUSEBUTTONDOWN else buttons&~bit
                    publish(True)
                elif kind==pg.MOUSEWHEEL and extended:
                    if not relative and pointer is None:continue
                    publish(True)
                    queue_input(impulse(keys.values(),buttons,(max(-4096,min(4096,event.x*120)),max(-4096,min(4096,event.y*120))),2),True)
            if now-last_heartbeat>=.033:
                if granted and not pg.key.get_focused() and armed:release()
                publish();last_heartbeat=now
            if pad_gate and now-last_pad>=.033:
                focused=bool(pg.key.get_focused())
                raw=pad_reader.poll() if focused else None
                generation=getattr(pad_reader,'generation',0)
                if generation!=pad_generation or raw is None:
                    if pad_gate.armed or armed and handheld:release()
                    pad_generation=generation;back_ready=False;back_down=False
                if handheld and raw is not None and focused:
                    back=pad_reader.buttons.get('BACK',False)
                    if not back:back_ready=True
                    if back and not back_down and back_ready:
                        back_ready=False
                        if pad_reader.buttons.get('START',False):
                            manual=True;done.set();break
                        if pad_gate.armed:release()
                        elif granted and displayed and now-last_frame<=1:
                            release();armed=True;pad_gate.arm()
                    back_down=back
                if granted:
                    report=pad_gate.sample(raw if armed and pad_gate.armed and focused and now-last_frame<=1 else None)
                    queue_input(report.encode(),True)
                last_pad=now
            time.sleep(.004)
    except Exception:
        failed=True
    finally:
        release();done.set()
        if native.poll() is None and recover and not manual and not unsafe and not failed:
            try:native.wait(timeout=.5)
            except Exception:pass
        code=native.poll()
        if native.poll() is None:native.terminate()
        try:native.wait(timeout=3)
        except Exception:native.kill();native.wait()
        for t in threads:t.join(timeout=1)
        if pad_reader is not None and hasattr(pad_reader,'close'):pad_reader.close()
        display.close()
    if manual:return ('closed',displayed) if recover else 0
    if unsafe or failed:return ('failed',displayed) if recover else 1
    if recover:return ('closed' if code==0 else 'retry',displayed)
    return code or 0
