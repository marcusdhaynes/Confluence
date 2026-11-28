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

def run_panel(native,play):
    import tkinter as tk
    root=tk.Tk();root.title('Confluence • Remote input');root.geometry('540x330')
    root.configure(bg='#182330')
    status=tk.StringVar(value='Requesting host permission…')
    tk.Label(root,textvariable=status,bg='#182330',fg='white',pady=12).pack(fill='x')
    pad=tk.Canvas(root,bg='#30465c',highlightthickness=0,takefocus=True)
    pad.pack(fill='both',expand=True,padx=12,pady=4)
    pad.create_text(15,15,anchor='nw',fill='white',text='Click here to focus. Move and click to control the host.\nVideo opens separately. Focus loss releases held input.')
    tk.Label(root,text='Close this window to disconnect. Control only with host consent.',bg='#182330',fg='white',pady=8).pack()
    latest=InputQueue();messages=queue.Queue();done=threading.Event()
    keys={};buttons=0;pointer=None;active=False;granted=False
    def publish(critical=False):
        if not granted: return
        data=snapshot(keys.values() if active else (),buttons if active else 0,pointer if active else None)
        if not latest.put(data,critical):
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
        try: play(native)
        except Exception as e: messages.put(str(e))
        finally: done.set()
    def release(_=None):
        nonlocal buttons,pointer,active
        keys.clear();buttons=0;pointer=None;active=False;publish(critical=True)
    def focus(_=None):
        nonlocal active
        active=True
    def key(event,down):
        if not active or not granted: return
        if down:
            code=key_code(event.keysym)
            if code is not None: keys[event.keycode]=code
        else: keys.pop(event.keycode,None)
        publish(critical=True)
        return 'break'
    def move(event):
        nonlocal pointer
        if not active or not granted: return
        pointer=(round(max(0,min(1,event.x/max(1,pad.winfo_width()-1)))*65535),
                 round(max(0,min(1,event.y/max(1,pad.winfo_height()-1)))*65535))
    def click(event,down):
        nonlocal buttons
        if down: pad.focus_set();focus();move(event)
        if not active or not granted: return
        bit={1:1,3:2,2:4}.get(event.num,0)
        buttons=(buttons|bit) if down else (buttons&~bit)
        publish(critical=True)
    def leave(_):
        nonlocal buttons,pointer
        buttons=0;pointer=None;publish(critical=True)
    def tick():
        nonlocal granted
        while True:
            try: line=messages.get_nowait()
            except queue.Empty: break
            if line=='INPUT GRANTED': granted=True;status.set('Control authorized • click the panel to focus')
            elif line.startswith('INPUT DENIED'): granted=False;release();status.set('Host denied remote input • view only')
            else: status.set(line)
        if done.is_set(): root.destroy();return
        publish();root.after(33,tick)
    pad.bind('<FocusIn>',focus);pad.bind('<FocusOut>',release);pad.bind('<Leave>',leave)
    pad.bind('<Motion>',move);pad.bind('<KeyPress>',lambda e:key(e,True));pad.bind('<KeyRelease>',lambda e:key(e,False))
    for i in (1,2,3):
        pad.bind(f'<ButtonPress-{i}>',lambda e:click(e,True))
        pad.bind(f'<ButtonRelease-{i}>',lambda e:click(e,False))
    def close():
        release();done.set();root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    threads=[threading.Thread(target=fn,daemon=True) for fn in (writer,stderr,playback)]
    for t in threads:t.start()
    root.after(33,tick)
    try: root.mainloop()
    finally:
        done.set()
        if native.poll() is None:native.terminate()
        try:native.wait(timeout=3)
        except Exception:native.kill();native.wait()
    return 0
