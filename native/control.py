"""Focused, visible input panel. Never captures global keyboard or mouse events."""
import queue
import struct
import threading

KEYS = {'BackSpace':8,'Tab':9,'Return':13,'Shift_L':16,'Shift_R':16,
        'Control_L':17,'Control_R':17,'Alt_L':18,'Alt_R':18,'Pause':19,
        'Caps_Lock':20,'Escape':27,'space':32,'Prior':33,'Next':34,'End':35,
        'Home':36,'Left':37,'Up':38,'Right':39,'Down':40,'Insert':45,'Delete':46,
        'Num_Lock':144,'Scroll_Lock':145,'semicolon':186,'equal':187,'comma':188,
        'minus':189,'period':190,'slash':191,'grave':192,'bracketleft':219,
        'backslash':220,'bracketright':221,'apostrophe':222}
KEYS.update({f'F{i}':111+i for i in range(1,13)})
KEYS.update({chr(i):i for i in range(65,91)})
KEYS.update({str(i):48+i for i in range(10)})
KEYS.update({f'KP_{i}':96+i for i in range(10)})

def key_code(keysym):
    return KEYS.get(keysym, KEYS.get(keysym.upper()))

def snapshot(keys=(),buttons=0,pointer=None):
    bits=bytearray(32)
    for k in keys:
        if k not in KEYS.values(): raise ValueError('Unsupported key')
        bits[k//8]|=1<<(k%8)
    if not 0<=buttons<=7 or (buttons and pointer is None): raise ValueError('Invalid mouse state')
    x,y=pointer or (0,0)
    if not 0<=x<=65535 or not 0<=y<=65535: raise ValueError('Invalid pointer')
    return struct.pack('>BBBBHH',1,int(pointer is not None),buttons,0,x,y)+bits

def impulse(keys=(),buttons=0,delta=(0,0),mode=1):
    if mode not in (1,2) or not 0<=buttons<=7 or any(not -4096<=v<=4096 for v in delta):
        raise ValueError('Invalid input impulse')
    bits=snapshot(keys)[8:]
    return struct.pack('>BBBBhh',2,0,buttons,mode,*delta)+bits

class InputQueue:
    """Ordered transitions, bounded backlog, and best-effort heartbeat updates."""
    def __init__(self):
        self.queue=queue.Queue(maxsize=16)
    def put(self,data,critical=False):
        try:
            self.queue.put_nowait(data)
            return True
        except queue.Full:
            # Never silently discard a press, release or focus-loss transition.
            return not critical
    def get(self,timeout):
        return self.queue.get(timeout=timeout)

def run_panel(native, recover=False, extended=False, controller_index=None,audio_player=None):
    import tkinter as tk
    from viewer import stream, map_pointer
    root=tk.Tk();root.title('Confluence • Remote desktop');root.geometry('1000x650');root.minsize(980,620)
    root.configure(bg='#182330')
    status=tk.StringVar(value='Requesting host permission…')
    tk.Label(root,textvariable=status,bg='#182330',fg='white',pady=12).pack(fill='x')
    pad=tk.Canvas(root,bg='#30465c',highlightthickness=0,takefocus=True)
    pad.pack(fill='both',expand=True,padx=12,pady=4)
    placeholder=pad.create_text(15,15,anchor='nw',fill='white',text='Waiting for encrypted video…')
    image_id=pad.create_image(0,0,anchor='nw')
    video_rect=None;image=None;latest_video=queue.Queue(maxsize=1)
    def publish_video(frame):
        try:latest_video.put_nowait(frame)
        except queue.Full:
            try:latest_video.get_nowait()
            except queue.Empty:pass
            latest_video.put_nowait(frame)
    tk.Label(root,text='Click video to control • Focus loss releases input • Close to disconnect',bg='#182330',fg='white',pady=8).pack()
    latest=InputQueue();messages=queue.Queue();done=threading.Event()
    relative=False; dx=dy=0; center=None
    pad_reader=pad_gate=None
    if controller_index is not None:
        from gamepad import XInput, FocusGate
        pad_reader=XInput(controller_index);pad_gate=FocusGate()
    keys={};buttons=0;pointer=None;active=False;granted=False
    manual_close=False; unsafe=False; displayed=False
    playback_failed=threading.Event()
    def publish(critical=False, wheel=None):
        nonlocal unsafe,dx,dy
        if not granted: return
        if active and relative:
            data=impulse(keys.values(),buttons,(dx,dy));critical=critical or bool(dx or dy)
            dx=dy=0
            if not latest.put(data,critical):
                unsafe=True;done.set();return
            if wheel is None:return
        if wheel is not None and active:
            data=impulse(keys.values(),buttons,wheel,2);critical=True
        else:
            data=snapshot(keys.values() if active else (),buttons if active else 0,pointer if active else None)
        if not latest.put(data,critical):
            unsafe=True
            status.set('Input backlog exceeded; disconnecting safely')
            done.set()
    def writer():
        try:
            while not done.is_set():
                try: data=latest.get(timeout=.2)
                except queue.Empty: continue
                native.stdin.write(data);native.stdin.flush()
        except (BrokenPipeError,OSError,ValueError): pass
    def stderr():
        for raw in native.stderr:
            line=raw.decode(errors='replace').strip()
            if line.startswith('INPUT '): messages.put(line)
    def playback():
        try: stream(native,publish_video,done,audio=audio_player.push if audio_player else None)
        except Exception as e: playback_failed.set();messages.put(str(e))
        finally: done.set()
    def release(_=None):
        nonlocal buttons,pointer,active,relative,dx,dy,center,unsafe
        keys.clear();buttons=0;pointer=None;active=False;relative=False;dx=dy=0;center=None
        pad.configure(cursor='');publish(critical=True)
        if pad_gate is not None and granted:
            if not latest.put(pad_gate.release().encode(),True):done.set();unsafe=True
        elif pad_gate is not None:pad_gate.release()
    def focus(_=None):
        nonlocal active
        if not recover: active=True
    def key(event,down):
        if relative and event.keysym=='Escape':
            if down:release();status.set('Relative mouse released • click video to control')
            return 'break'
        if not active or not granted or video_rect is None: return
        if down:
            code=key_code(event.keysym)
            if code is not None: keys[event.keycode]=code
        else: keys.pop(event.keycode,None)
        publish(critical=True)
        return 'break'
    def move(event):
        nonlocal pointer,dx,dy,center
        if not active or not granted: return
        if video_rect is None:return
        if relative:
            if center is None:return
            x,y=center
            if (event.x,event.y)==center:return
            dx=max(-4096,min(4096,dx+event.x-x));dy=max(-4096,min(4096,dy+event.y-y))
            pad.event_generate('<Motion>',x=x,y=y,warp=True)
            return
        point=map_pointer(event.x,event.y,video_rect)
        if point is None:
            if pointer is not None:leave(event)
            return
        pointer=point
    def click(event,down):
        nonlocal buttons,active
        if down:
            if recover and not active:
                if not granted or video_rect is None or map_pointer(event.x,event.y,video_rect) is None:return
                pad.focus_set();active=True;move(event)
                # First click arms input locally; it must not click the remote host.
                return
            pad.focus_set();focus()
            if not relative:move(event)
        if not active or not granted or (pointer is None and not relative): return
        if relative and (dx or dy):
            publish(critical=True)
            if done.is_set():return
        bit={1:1,3:2,2:4}.get(event.num,0)
        buttons=(buttons|bit) if down else (buttons&~bit)
        publish(critical=True)
    def leave(_):
        nonlocal buttons,pointer
        if relative:release();return
        buttons=0;pointer=None;publish(critical=True)
    def arm_relative():
        nonlocal relative,active,center,dx,dy
        if not extended or not granted or video_rect is None:return
        release();pad.focus_set();active=True;relative=True;dx=dy=0
        x,y,w,h=video_rect;center=(x+w//2,y+h//2)
        pad.configure(cursor='none');pad.event_generate('<Motion>',x=center[0],y=center[1],warp=True)
        status.set('Relative mouse • Esc or focus loss releases capture')
    def scroll(event):
        if not extended or not active or not granted or video_rect is None:return
        if not relative and map_pointer(event.x,event.y,video_rect) is None:return
        if not relative:move(event);publish(critical=True)
        delta=120 if getattr(event,'num',None)==4 else -120 if getattr(event,'num',None)==5 else int(getattr(event,'delta',0))
        delta=max(-4096,min(4096,delta))
        if delta:publish(critical=True,wheel=(delta,0) if event.state&1 else (0,delta))
        return 'break'
    if pad_gate is not None:
        def arm_pad():
            if not granted or video_rect is None:return
            pad.focus_set();pad_gate.arm();status.set('Controller armed • release all controls once to begin')
        tk.Button(root,text='Enable Controller',command=arm_pad).pack(pady=3)
    if extended:
        tk.Button(root,text='Relative Mouse (Experimental)',command=arm_relative).pack(pady=3)
        pad.bind('<MouseWheel>',scroll);pad.bind('<Button-4>',scroll);pad.bind('<Button-5>',scroll)
    def tick():
        nonlocal granted,video_rect,image,displayed,unsafe
        try:
            w,h,rgb=latest_video.get_nowait()
            image=tk.PhotoImage(data=f'P6\n{w} {h}\n255\n'.encode()+rgb,format='PPM')
            pad.itemconfigure(image_id,image=image);pad.itemconfigure(placeholder,state='hidden');displayed=True
            if audio_player:audio_player.video_presented()
        except queue.Empty:pass
        if image is not None:
            w,h=image.width(),image.height()
            left=(pad.winfo_width()-w)//2;top=(pad.winfo_height()-h)//2
            pad.coords(image_id,left,top);video_rect=(left,top,w,h)
        while True:
            try: line=messages.get_nowait()
            except queue.Empty: break
            if line=='INPUT GRANTED': granted=True;status.set('Control authorized • click the video to focus')
            elif line.startswith('INPUT DENIED'): granted=False;release();status.set('Host denied remote input • view only')
            else: status.set(line)
        if done.is_set(): root.destroy();return
        publish()
        if pad_gate is not None and granted:
            report=pad_gate.sample(pad_reader.poll() if pad_gate.armed and root.focus_get()==pad else None)
            if not latest.put(report.encode(),True):unsafe=True;done.set()
        root.after(16 if extended or pad_gate is not None else 33,tick)
    pad.bind('<FocusIn>',focus);pad.bind('<FocusOut>',release);pad.bind('<Leave>',leave)
    pad.bind('<Motion>',move);pad.bind('<KeyPress>',lambda e:key(e,True));pad.bind('<KeyRelease>',lambda e:key(e,False))
    for i in (1,2,3):
        pad.bind(f'<ButtonPress-{i}>',lambda e:click(e,True))
        pad.bind(f'<ButtonRelease-{i}>',lambda e:click(e,False))
    def close():
        nonlocal manual_close
        manual_close=True;release();done.set();root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    threads=[threading.Thread(target=fn,daemon=True) for fn in (writer,stderr,playback)]
    for t in threads:t.start()
    root.after(33,tick)
    try: root.mainloop()
    finally:
        done.set()
        if native.poll() is None and recover and not manual_close and not unsafe:
            try:native.wait(timeout=.5)
            except Exception:pass
        code=native.poll()
        if native.poll() is None:native.terminate()
        try:native.wait(timeout=3)
        except Exception:native.kill();native.wait()
        for t in threads:t.join(timeout=1)
    if recover:
        if manual_close:return ('closed',displayed)
        if unsafe or playback_failed.is_set():return ('failed',displayed)
        if code==0:return ('closed',displayed)
        return ('retry',displayed)
    return 0
