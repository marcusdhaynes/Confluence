"""Confluence desktop launcher. No account credentials or pairing secrets on disk."""
import hashlib
import ipaddress
import os
import pathlib
import platform
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from dataclasses import dataclass
from codec import ENCODER_CHOICES
from render import RENDERERS,HWDEC

ROOT=pathlib.Path(__file__).resolve().parent
FROZEN=bool(getattr(sys,'frozen',False))
APP_DIR=pathlib.Path(sys.executable).resolve().parent if FROZEN else ROOT
NATIVE_NAME='confluence-native-probe.exe' if os.name=='nt' else 'confluence-native-probe'
DEFAULT_NATIVE=APP_DIR/NATIVE_NAME if FROZEN else ROOT/'target'/'release'/NATIVE_NAME

def media_command(args):
    prefix=[sys.executable,'--media-worker'] if FROZEN else [sys.executable,str(ROOT/'media.py')]
    return [*prefix,*args]
BROWSER='https://marcusdhaynes.github.io/Confluence/'
TOKEN=re.compile(r'^[0-9a-fA-F]{64}$')
PROFILES={'Bad Internet':(320,20,750),'Balanced':(640,30,2500),'Gaming':(1280,60,6000),'High Quality':(1920,60,12000),'Pi Economy':(640,20,1200),'Pi Balanced':(1280,30,3500)}
PI_LIMITS={'Pi Economy':'360p','Pi Balanced':'720p'}

def existing(value,label):
    p=pathlib.Path(value).expanduser()
    if not value or not p.is_file():raise ValueError(label+' must be an existing file.')
    return str(p.resolve())

def endpoint(value,bind=False):
    ip,sep,port=value.strip().rpartition(':')
    if not sep or not port.isdecimal() or not 1<=int(port)<=65535:
        raise ValueError('Enter an IPv4 address and port.')
    try:ipaddress.IPv4Address(ip)
    except ValueError:raise ValueError('Native QUIC currently requires an IPv4 address.')
    return ip+':'+str(int(port))

def certificate(path):
    p=pathlib.Path(existing(path,'Public certificate'))
    if not 1<=p.stat().st_size<=65536:raise ValueError('Invalid public certificate size.')
    raw=p.read_bytes()
    if raw[0]!=0x30:raise ValueError('Expected public DER certificate.')
    return hashlib.sha256(raw).hexdigest()

@dataclass
class Options:
    native:str
    address:str='127.0.0.1:45455'
    cert:str=''
    key:str=''
    source:str='synthetic'
    profile:str='Balanced'
    encoder:str='auto'
    renderer:str='auto'
    hwdec:str='auto-safe'
    recover:bool=True
    adaptive:bool=False
    control:bool=False
    extended:bool=False
    gamepad:str='Off'
    gamepad_dll:str=''
    audio:bool=False
    av_sync:bool=False
    audio_source:str='synthetic'
    audio_device:str=''
    opus_library:str=''
    volume:int=100
    fullscreen:bool=False
    screen_device:str=''
    token:str=''
    trust_viewer_cert:str=''
    viewer_cert:str=''
    viewer_key:str=''
    relay_server:str=''
    relay_config:str=''
    relay_mode:str='direct'
    relay_service:str=''
    relay_ticket:str=''

def build(o,mode,system=None,which=shutil.which):
    system=system or platform.system()
    if mode not in ('host','viewer'):raise ValueError('Invalid session mode.')
    if not which('ffmpeg'):raise ValueError('Install FFmpeg and put it on PATH.')
    native=existing(o.native,'Native executable')
    if o.profile not in PROFILES:raise ValueError('Invalid streaming profile.')
    width,fps,kbps=PROFILES[o.profile]
    cmd=['--native',native,'--fps',str(fps)]
    env={}
    if o.recover:cmd+=['--recover']
    if o.av_sync:
        if not o.audio or not o.recover or (mode=='viewer' and (not o.control or o.renderer=='legacy')):raise ValueError('Timestamped A/V requires audio, recovery and SDL control viewer.')
        cmd+=['--av-sync']
    if o.audio:
        if not o.recover:raise ValueError('Audio requires recovery mode.')
        if mode=='viewer' and not which('ffplay'):raise ValueError('Audio playback requires FFplay.')
        if not 0<=o.volume<=100:raise ValueError('Audio volume must be 0–100.')
        if system=='Windows' and not o.opus_library:raise ValueError('Select a trusted local Opus DLL.')
        cmd+=['--audio','--audio-volume',str(o.volume)]
        if o.opus_library:cmd+=['--opus-library',existing(o.opus_library,'Opus library')]
    if mode=='host':
        if o.source not in ('synthetic','screen') or o.encoder not in ENCODER_CHOICES:raise ValueError('Invalid capture option.')
        if o.adaptive and o.encoder=='mjpeg':raise ValueError('Adaptive quality requires H.264.')
        cert=existing(o.cert,'Public certificate');private=existing(o.key,'Private key')
        if cert==private:raise ValueError('Public certificate and private key must be different files.')
        cmd+=['--serve','--bind',endpoint(o.address,True),'--cert',cert,'--key',private,
              '--source',o.source,'--encoder',o.encoder,'--width',str(width),'--bitrate',str(kbps)]
        if o.trust_viewer_cert:cmd+=['--trust-viewer-cert',existing(o.trust_viewer_cert,'Approved viewer certificate')]
        if o.source=='screen':
            cmd+=['--allow-screen-capture']
            if system=='Darwin':
                if not o.screen_device.isdecimal():raise ValueError('Enter AVFoundation screen index.')
                cmd+=['--device',o.screen_device]
        if o.control:
            if system!='Windows' or o.source!='screen':raise ValueError('Remote control requires Windows screen capture.')
            cmd+=['--allow-input']
        if o.gamepad_dll:
            if not o.control:raise ValueError('Virtual controller requires explicit input authorization.')
            cmd+=['--gamepad-dll',existing(o.gamepad_dll,'Virtual controller DLL')]
        if o.adaptive:cmd+=['--adaptive-quality']
        if o.audio:
            if o.audio_source not in ('synthetic','system'):raise ValueError('Invalid audio source.')
            if o.audio_source=='system' and not o.audio_device.strip():raise ValueError('Select an explicit loopback audio device.')
            cmd+=['--allow-audio-capture','--audio-source',o.audio_source]
            if o.audio_device:cmd+=['--audio-device',o.audio_device]
    else:
        cert=existing(o.cert,'Trusted public certificate')
        if not TOKEN.fullmatch(o.token):raise ValueError('Enter the 64-character host pairing token.')
        env['CONFLUENCE_TOKEN']=o.token
        cmd+=['--view','--address',endpoint(o.address),'--trust-cert',cert]
        if bool(o.viewer_cert)!=bool(o.viewer_key):raise ValueError('Viewer certificate and private key must be provided together.')
        if o.viewer_cert:
            vc=existing(o.viewer_cert,'Viewer public certificate');vk=existing(o.viewer_key,'Viewer private key')
            if vc==vk:raise ValueError('Viewer certificate and private key must differ.')
            cmd+=['--viewer-cert',vc,'--viewer-key',vk]
        if o.control:
            if o.profile in PI_LIMITS:
                if o.renderer=='legacy':raise ValueError('Pi decode limits require SDL display')
                cmd+=['--decode-limit',PI_LIMITS[o.profile]]
            if o.renderer not in RENDERERS or o.hwdec not in HWDEC:raise ValueError('Invalid control renderer or decoder.')
            if o.renderer=='legacy' and o.fullscreen:raise ValueError('Fullscreen requires SDL control display.')
            cmd+=['--control','--renderer',o.renderer,'--hwdec',o.hwdec]
            if o.fullscreen:cmd+=['--fullscreen']
            if o.extended:cmd+=['--extended-input']
            if o.gamepad!='Off':
                if system not in ('Windows','Linux') or o.gamepad not in ('0','1','2','3'):raise ValueError('Controller requires Windows/Linux and slot 0–3.')
                if system=='Linux' and o.renderer=='legacy':raise ValueError('Linux controllers require SDL display.')
                cmd+=['--gamepad',o.gamepad]
        else:
            if o.gamepad!='Off' or o.extended:raise ValueError('Controller and relative mouse require control mode.')
            if o.renderer not in RENDERERS or o.hwdec not in HWDEC:raise ValueError('Invalid renderer option.')
            if o.renderer in ('gpu','software') and not which('mpv'):raise ValueError('Selected renderer requires mpv.')
            if o.renderer=='legacy' and not which('ffplay'):raise ValueError('Selected renderer requires FFplay.')
            if not which('mpv') and not which('ffplay'):raise ValueError('Install mpv or FFplay.')
            if o.audio and not which('ffplay'):raise ValueError('Audio playback requires FFplay.')
            cmd+=['--renderer',o.renderer,'--hwdec',o.hwdec]
            if o.fullscreen:cmd+=['--fullscreen']
    if o.relay_service or o.relay_ticket:
        from relay_client import origin,valid_token
        origin(o.relay_service)
        if not valid_token(o.relay_ticket) or o.relay_server or o.relay_config or not o.recover:raise ValueError('Use trusted service and a fresh role ticket, with recovery enabled.')
        if mode=='host':
            if not o.trust_viewer_cert or o.control or o.address.split(':')[0] not in ('0.0.0.0','127.0.0.1'):raise ValueError('Allocated relay host needs approved viewer, view-only and fixed local bind.')
        elif o.control or not o.viewer_cert or not o.viewer_key or o.relay_mode not in ('auto','relay-only'):raise ValueError('Allocated relay viewer needs mutual TLS and view-only mode.')
        cmd+=['--relay-service',o.relay_service,'--relay-mode',o.relay_mode];env['CONFLUENCE_RELAY_TICKET']=o.relay_ticket
    elif o.relay_server or o.relay_config or o.relay_mode!='direct':
        if not o.relay_server or not o.relay_config or not o.recover:raise ValueError('Relay requires a server, private configuration and recovery.')
        from relay import read_config,key,address
        remote=address(o.relay_server)
        if not remote[1]:raise ValueError('Relay port must be nonzero.')
        config=existing(o.relay_config,'Private relay config')
        data=read_config(config);key(data['key'])
        if data.get('role')!=mode:raise ValueError('Use the correct role-specific relay config.')
        if mode=='host':
            if not o.trust_viewer_cert or o.address.split(':')[0] not in ('0.0.0.0','127.0.0.1'):raise ValueError('Relay host requires an approved viewer and a loopback or wildcard bind.')
        elif o.control or not o.viewer_cert or not o.viewer_key or o.relay_mode not in ('auto','relay-only'):raise ValueError('Relay viewer requires view-only recovery and its own certificate/key.')
        cmd+=['--relay-server',o.relay_server,'--relay-config',config,'--relay-mode',o.relay_mode]
    return cmd,env

def redact(line):
    if 'PAIRING TOKEN ' in line:
        token=line.split('PAIRING TOKEN ',1)[1].strip()
        if TOKEN.fullmatch(token):return ('token',token)
        return ('log','[Pairing token omitted]')
    return ('log',re.sub(r'(?i)(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])','[64-character value omitted]',line)[:500])

class Session:
    def __init__(self):
        self.proc=None;self.temp=None;self.reader=None;self.messages=queue.Queue(maxsize=256)
        self.stop_at=None;self.forced=False;self.lock=threading.Lock();self.secret=None
    def active(self):return self.proc is not None
    def start(self,args,extra_env):
        if self.active():raise RuntimeError('Disconnect the active session first.')
        self.temp=tempfile.TemporaryDirectory(prefix='confluence-session-')
        self.stop_at=None;self.forced=False
        with self.lock:self.secret=None
        while True:
            try:self.messages.get_nowait()
            except queue.Empty:break
        env=os.environ.copy();env.pop('CONFLUENCE_TOKEN',None);env.update(extra_env);env['PYTHONUNBUFFERED']='1'
        flags={'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
        try:
            self.proc=subprocess.Popen(media_command([*args,'--stop-file',str(pathlib.Path(self.temp.name)/'stop')]),
                  stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env,bufsize=0,**flags)
        except Exception:
            self.temp.cleanup();self.temp=None;raise
        proc=self.proc
        def read():
            for raw in iter(proc.stdout.readline,b''):
                kind,value=redact(raw.decode(errors='replace').rstrip())
                if kind=='token':
                    with self.lock:self.secret=value
                    continue
                try:self.messages.put_nowait(value)
                except queue.Full:pass
        self.reader=threading.Thread(target=read,daemon=True);self.reader.start()
    def take_token(self):
        with self.lock:
            token=self.secret;self.secret=None;return token
    def request_stop(self):
        if self.active() and self.stop_at is None:
            pathlib.Path(self.temp.name,'stop').touch()
            self.stop_at=time.monotonic()
    def poll(self):
        if not self.active():return None
        if self.stop_at is not None and time.monotonic()-self.stop_at>18 and self.proc.poll() is None and not self.forced:
            self.forced=True
            # Last resort: force the child tree only after graceful stop failed.
            if os.name=='nt':
                subprocess.Popen(['taskkill','/PID',str(self.proc.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            else:
                try:os.killpg(self.proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
        code=self.proc.poll()
        if code is None:return None
        self.reader.join(timeout=.2)
        if not self.reader.is_alive():self.proc.stdout.close()
        self.proc=None;self.temp.cleanup();self.temp=None
        with self.lock:self.secret=None
        return code,self.forced

def main(pi=False):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    root=tk.Tk();root.title('Confluence | Raspberry Pi' if pi else 'Confluence | Desktop');root.geometry('900x760');root.minsize(780,620)
    root.configure(bg='#101a26')
    style=ttk.Style(root);style.theme_use('clam')
    style.configure('.',background='#182637',foreground='#e8f1f7',fieldbackground='#25384b',font=('Segoe UI',10))
    style.configure('TButton',padding=7);style.configure('TNotebook.Tab',padding=(18,8))
    style.configure('Title.TLabel',font=('Segoe UI',22,'bold'),foreground='#a7dbf0',background='#101a26')
    ttk.Label(root,text='CONFLUENCE',style='Title.TLabel').pack(anchor='w',padx=20,pady=(16,2))
    ttk.Label(root,text='Direct encrypted desktop streaming · Experimental native launcher').pack(anchor='w',padx=20,pady=(0,12))
    session=Session();closing=False;identity_busy=False;identity_results=queue.Queue()
    host_token=tk.StringVar();status=tk.StringVar(value='Ready · no session active')
    notebook=ttk.Notebook(root);notebook.pack(fill='both',expand=True,padx=16,pady=8)
    default=DEFAULT_NATIVE
    vars={}
    def panel(name):
        p=ttk.Frame(notebook,padding=14);notebook.add(p,text=name);p.columnconfigure(1,weight=1);return p
    def field(p,row,label,key,value='',choices=None,secret=False,browse=False,boolean=False):
        ttk.Label(p,text=label).grid(row=row,column=0,sticky='w',pady=4,padx=(0,12))
        v=(tk.BooleanVar(value=value) if boolean else tk.StringVar(value=value));vars[key]=v
        if boolean:w=ttk.Checkbutton(p,variable=v)
        elif choices:w=ttk.Combobox(p,textvariable=v,values=choices,state='readonly')
        else:w=ttk.Entry(p,textvariable=v,show='•' if secret else '')
        w.grid(row=row,column=1,sticky='ew',pady=4)
        if browse:
            def pick():
                path=filedialog.askopenfilename(parent=root)
                if path:v.set(path)
            ttk.Button(p,text='Browse',command=pick).grid(row=row,column=2,padx=(8,0))
    host=panel('Host')
    field(host,0,'Bind address','h_address','127.0.0.1:45455')
    field(host,1,'Public certificate','h_cert',browse=True)
    field(host,2,'Private key (never share)','h_key',browse=True)
    field(host,3,'Capture source','source','synthetic',('synthetic','screen'))
    field(host,4,'macOS screen index','screen_device')
    field(host,5,'Streaming profile','h_profile','Pi Balanced' if pi else 'Balanced',tuple(PROFILES))
    field(host,6,'Video encoder','encoder','auto',ENCODER_CHOICES)
    field(host,7,'Adaptive quality','adaptive',False,boolean=True)
    field(host,8,'Allow remote keyboard/mouse','h_control',False,boolean=True)
    field(host,9,'Virtual controller DLL (optional)','gamepad_dll',browse=True)
    field(host,10,'Recovery','h_recover',True,boolean=True)
    join=panel('Connect')
    field(join,0,'Host or local relay IPv4 address','v_address','127.0.0.1:45455')
    field(join,1,'Trusted public certificate','v_cert',browse=True)
    field(join,2,'Pairing token','token',secret=True)
    field(join,3,'Streaming profile / expected FPS','v_profile','Pi Balanced' if pi else 'Balanced',tuple(PROFILES))
    field(join,4,'Remote control','v_control',False,boolean=True)
    field(join,5,'Relative mouse / wheel','extended',False,boolean=True)
    field(join,6,'Controller slot','gamepad','Off',('Off','0','1','2','3'))
    field(join,7,'Recovery','v_recover',True,boolean=True)
    field(join,8,'Video renderer','renderer','auto',RENDERERS)
    field(join,9,'Hardware decoder','hwdec','auto-safe',HWDEC)
    field(join,10,'Fullscreen','fullscreen',False,boolean=True)
    settings=panel('Settings')
    field(settings,0,'Native executable','native',str(default),browse=True)
    field(settings,1,'Host audio','h_audio',False,boolean=True)
    field(settings,2,'Viewer audio','v_audio',False,boolean=True)
    field(settings,3,'Host audio source','audio_source','synthetic',('synthetic','system'))
    field(settings,4,'Explicit audio loopback device','audio_device')
    field(settings,5,'Trusted Opus library','opus_library',browse=True)
    field(settings,6,'Audio volume (0–100)','volume','100')
    field(settings,7,'Timestamped A/V (both peers; CPU decode)','av_sync',False,boolean=True)
    ttk.Label(settings,text='Account and device registry open in the browser; native account signaling is not integrated.').grid(row=7,column=0,columnspan=3,sticky='w',pady=8)
    ttk.Button(settings,text='Open Account and Browser Client',command=lambda:webbrowser.open(BROWSER)).grid(row=8,column=0,columnspan=3,sticky='w')
    ttk.Label(settings,text='Self-hosted relay: run relay.py adapters separately, then connect using the local viewer address.').grid(row=9,column=0,columnspan=3,sticky='w',pady=8)
    updates=panel('Updates')
    update_status=tk.StringVar(value='Unsigned preview updates require explicit approval.')
    update_events=queue.Queue();update_busy=False;candidate=None;staged=None;last_check=0
    ttk.Label(updates,textvariable=update_status,wraplength=620).grid(row=0,column=0,columnspan=3,sticky='w',pady=8)
    field(updates,1,'Check hourly while open','auto_update_check',False,boolean=True)
    ttk.Label(updates,text='Downloads are verified against GitHub SHA-256 checksums. They are not publisher-signed. The previous application is retained. Updates never run during a session.',wraplength=620).grid(row=2,column=0,columnspan=3,sticky='w',pady=8)
    def update_work(kind,fn):
        nonlocal update_busy
        if update_busy or session.active() or identity_busy or cloud_busy:return
        update_busy=True;update_status.set('Checking…' if kind=='check' else 'Downloading and testing preview…')
        def worker():
            try:update_events.put((kind,fn(),None))
            except Exception as e:update_events.put((kind,None,str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def check_updates():
        nonlocal last_check
        if not FROZEN:return
        last_check=time.monotonic()
        from update import check
        update_work('check',lambda:check(APP_DIR))
    def install_update():
        if not candidate or not FROZEN or session.active() or update_busy:return
        if not messagebox.askyesno('Unsigned preview','Download and execute the self-test of '+candidate['tag']+'? GitHub checksums verify integrity, not publisher identity. Continue only if you trust this repository.',parent=root):return
        folder=filedialog.askdirectory(parent=root,title='Choose a folder for the new separate preview')
        if not folder:return
        from update import stage_release
        release=dict(candidate)
        update_work('stage',lambda:stage_release(release,folder,sys.executable))
    def launch_build(path):
        if session.active() or update_busy or identity_busy or not path:return
        if not messagebox.askyesno('Switch preview','Launch this application?\n'+str(path)+'\nThe current version remains installed.',parent=root):return
        try:subprocess.Popen([str(path)],cwd=path.parent);root.destroy()
        except OSError as e:messagebox.showerror('Launch failed',str(e),parent=root)
    def rollback():
        from update import previous_build
        try:
            path=previous_build(APP_DIR)
            if path:launch_build(path)
            else:messagebox.showinfo('Rollback','No previous build link. You can reopen the previous application manually.',parent=root)
        except Exception as e:messagebox.showerror('Rollback',str(e),parent=root)
    check_button=ttk.Button(updates,text='Check for Preview Updates',command=check_updates);check_button.grid(row=3,column=0,sticky='w',pady=4)
    install_button=ttk.Button(updates,text='Download and Stage',command=install_update);install_button.grid(row=3,column=1,sticky='w',pady=4)
    launch_button=ttk.Button(updates,text='Launch Staged Preview',command=lambda:launch_build(staged));launch_button.grid(row=4,column=0,sticky='w',pady=4)
    rollback_button=ttk.Button(updates,text='Open Previous Version',command=rollback);rollback_button.grid(row=4,column=1,sticky='w',pady=4)
    ttk.Button(updates,text='Release Downloads',command=lambda:webbrowser.open('https://github.com/marcusdhaynes/Confluence/releases')).grid(row=5,column=0,sticky='w',pady=4)
    devices=panel('Device Identity')
    ttk.Label(devices,text='Optional mutual TLS: exchange public certificates privately and verify their fingerprints. The host requires the approved viewer certificate plus the existing pairing token. Never share private keys.',wraplength=620).grid(row=0,column=0,columnspan=3,sticky='w',pady=8)
    field(devices,1,'Host: approved viewer certificate','trust_viewer_cert',browse=True)
    field(devices,2,'Viewer: own public certificate','viewer_cert',browse=True)
    field(devices,3,'Viewer: own private key','viewer_key',browse=True)
    ttk.Label(devices,text='Create a separate identity via Create New Host Identity on the other device, then use its public/private files here. Clear these fields to use legacy token-only viewer authorization.',wraplength=620).grid(row=4,column=0,columnspan=3,sticky='w',pady=8)
    cloud_panel=panel('Cloud Devices')
    from cloud import Account
    cloud_account=Account();cloud_events=queue.Queue();cloud_busy=False;cloud_rows=[]
    cloud_status=tk.StringVar(value='Sign in to list public certificates in your account.')
    field(cloud_panel,0,'Account email','cloud_email')
    field(cloud_panel,1,'Password','cloud_password',secret=True)
    field(cloud_panel,2,'Register local identity as','cloud_name')
    field(cloud_panel,3,'Registered identity source','cloud_source','Host',('Host','Viewer'))
    ttk.Label(cloud_panel,textvariable=cloud_status,wraplength=620).grid(row=4,column=0,columnspan=3,sticky='w',pady=8)
    cloud_list=tk.Listbox(cloud_panel,height=5,bg='#25384b',fg='#e8f1f7',exportselection=False)
    cloud_list.grid(row=5,column=0,columnspan=3,sticky='ew')
    def cloud_work(kind,fn,allow_active=False):
        nonlocal cloud_busy
        if cloud_busy or (session.active() and not allow_active) or identity_busy or update_busy:return
        cloud_busy=True;cloud_status.set('Working…')
        def worker():
            try:cloud_events.put((kind,fn(),None))
            except Exception as e:cloud_events.put((kind,None,str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def cloud_login():
        email=get('cloud_email');password=get('cloud_password');vars['cloud_password'].set('')
        def work():
            cloud_account.signin(email,password);return cloud_account.list()
        cloud_work('list',work)
    def cloud_register():
        name=get('cloud_name');source=get('cloud_source')
        cert=get('h_cert') if source=='Host' else get('viewer_cert')
        key=get('h_key') if source=='Host' else get('viewer_key')
        try:native=existing(get('native'),'Native executable');cert=existing(cert,'Public certificate');key=existing(key,'Private key')
        except ValueError as e:messagebox.showerror('Register identity',str(e),parent=root);return
        if not messagebox.askyesno('Register public certificate','Upload only this public certificate to your account? The private key stays local. Registration is not server-side proof of ownership.',parent=root):return
        def work():
            cloud_account.register(name,cert,key,native);return cloud_account.list()
        cloud_work('list',work)
    def cloud_selection():
        selected=cloud_list.curselection()
        if not selected:return None
        return cloud_rows[selected[0]]
    def cloud_export(target):
        row=cloud_selection()
        if row is None:return
        if not messagebox.askyesno('Approve device certificate','Confirm this fingerprint through an independent trusted channel before using it:\n\n'+row['public_key_fingerprint']+'\n\nThe certificate will be pinned locally. Cloud revocation does not invalidate previously downloaded pins.',parent=root):return
        path=filedialog.asksaveasfilename(parent=root,defaultextension='.der',initialfile='approved-device.der')
        if not path:return
        try:native=existing(get('native'),'Native executable')
        except ValueError as e:messagebox.showerror('Export',str(e),parent=root);return
        cloud_work(target,lambda:cloud_account.export(row,path,native))
    def cloud_revoke():
        row=cloud_selection()
        if row and messagebox.askyesno('Revoke device','Remove this device from cloud discovery? Previously downloaded certificates and active sessions are not remotely revoked.',parent=root):
            def work():
                cloud_account.revoke(row);return cloud_account.list()
            cloud_work('list',work)
    cloud_buttons=[]
    for r,c,label,fn,need in [(6,0,'Sign In',cloud_login,False),(6,1,'Sign Out',lambda:cloud_work('logout',cloud_account.signout),True),(7,0,'Register Local Identity',cloud_register,True),(7,1,'Refresh',lambda:cloud_work('list',cloud_account.list),True),(8,0,'Use as Trusted Host',lambda:cloud_export('v_cert'),True),(8,1,'Use as Approved Viewer',lambda:cloud_export('trust_viewer_cert'),True),(9,0,'Revoke Selected Device',cloud_revoke,True)]:
        button=ttk.Button(cloud_panel,text=label,command=fn);button.grid(row=r,column=c,sticky='ew',padx=3,pady=3);cloud_buttons.append((button,need))
    invite_panel=panel('Native Invitations')
    invite_status=tk.StringVar(value='Start a mutually authenticated host, then publish to the approved viewer.')
    invite_rows=[];published=None;host_snapshot=None;host_started=0;host_connected=False;loaded_until=0
    field(invite_panel,0,'Reachable private host IP:port','invite_address')
    ttk.Label(invite_panel,textvariable=invite_status,wraplength=620).grid(row=1,column=0,columnspan=3,sticky='w',pady=8)
    invite_list=tk.Listbox(invite_panel,height=5,bg='#25384b',fg='#e8f1f7',exportselection=False)
    invite_list.grid(row=2,column=0,columnspan=3,sticky='ew')
    def publish_invitation():
        if not host_snapshot or not host_token.get() or host_connected or time.monotonic()-host_started>35:return
        addr=get('invite_address')
        try:
            from cloud import private_endpoint
            ip,port=private_endpoint(addr)
            if port!=int(host_snapshot[2].rsplit(':',1)[1]):raise ValueError('Advertised port must match the running host port')
            if host_snapshot[2].split(':')[0] not in ('0.0.0.0',ip):raise ValueError('Advertised address must match the host bind or a wildcard bind')
        except ValueError as e:messagebox.showerror('Publish invitation',str(e),parent=root);return
        if not messagebox.askyesno('Publish invitation','Share the private endpoint and temporary pairing token with this account for 45 seconds? The approved viewer must still authenticate with its private key. The server stores this token temporarily.',parent=root):return
        snap=host_snapshot;token=host_token.get()
        cloud_work('invite_publish',lambda:cloud_account.publish_invite(snap[0],snap[1],addr,token),allow_active=True)
    def refresh_invitations():
        try:fp=certificate(get('viewer_cert'))
        except ValueError as e:messagebox.showerror('Invitations',str(e),parent=root);return
        cloud_work('invite_list',lambda:cloud_account.invitations(fp))
    def claim_invitation():
        sel=invite_list.curselection()
        if not sel:return
        row=invite_rows[sel[0]]
        if not messagebox.askyesno('Approve host','Independently confirm this host certificate fingerprint:\n\n'+row['host_fingerprint']+'\n\nRetrieve one-time private-network connection details?',parent=root):return
        try:
            fp=certificate(get('viewer_cert'));native=existing(get('native'),'Native executable')
            existing(get('viewer_key'),'Viewer private key')
        except ValueError as e:messagebox.showerror('Invitation',str(e),parent=root);return
        path=filedialog.asksaveasfilename(parent=root,defaultextension='.der',initialfile='invited-host.der')
        if path:cloud_work('invite_claim',lambda:cloud_account.claim_invite(row,fp,path,native))
    def cancel_invitation():
        if published:
            iid=published
            cloud_work('invite_cancel',lambda:cloud_account.cancel_invite(iid),allow_active=True)
    publish_button=ttk.Button(invite_panel,text='Publish Running Host',command=publish_invitation);publish_button.grid(row=3,column=0,sticky='ew',pady=4)
    cancel_button=ttk.Button(invite_panel,text='Cancel Invitation',command=cancel_invitation);cancel_button.grid(row=3,column=1,sticky='ew',pady=4)
    invite_refresh=ttk.Button(invite_panel,text='Find Invitations',command=refresh_invitations);invite_refresh.grid(row=4,column=0,sticky='ew',pady=4)
    invite_claim=ttk.Button(invite_panel,text='Load Selected Invitation',command=claim_invitation);invite_claim.grid(row=4,column=1,sticky='ew',pady=4)
    ttk.Label(invite_panel,text='Same-account private IPv4 sessions only. Host and viewer certificates must already be registered. Invitation retrieval is single-use; explicitly click Connect after loading. Cancellation removes discovery, not an active native connection.',wraplength=620).grid(row=5,column=0,columnspan=3,sticky='w',pady=8)
    routing=panel('Routing')
    ttk.Label(routing,text='Optional operator-configured relay. Generate fresh role-specific keys and run the authorized single-pair relay server before each session. Do not expose the experimental server publicly.',wraplength=620).grid(row=0,column=0,columnspan=3,sticky='w',pady=8)
    field(routing,1,'Relay server IPv4 / hostname:port','relay_server')
    field(routing,2,'Host private relay configuration','host_relay_config',browse=True)
    field(routing,3,'Viewer private relay configuration','viewer_relay_config',browse=True)
    field(routing,4,'Enable relay on host','host_relay_enabled',False,boolean=True)
    field(routing,5,'Viewer connection mode','relay_mode','direct',('direct','auto','relay-only'))
    ttk.Label(routing,text='Auto prefers direct QUIC, then tries the configured adapter. Fresh relay.py generate --punch keys enable authenticated peer rendezvous before relaying media. Both routes use the same pinned host/viewer identities and pairing token. Relay fallback currently supports view-only recovery, not remote control.',wraplength=620).grid(row=6,column=0,columnspan=3,sticky='w',pady=8)
    field(routing,7,'Allocated relay HTTPS origin (optional)','relay_service')
    field(routing,8,'Host one-time relay ticket','host_relay_ticket',secret=True)
    field(routing,9,'Viewer one-time relay ticket','viewer_relay_ticket',secret=True)
    ttk.Label(routing,text='With a trusted HTTPS origin, role tickets replace manual relay files. Enable host relay / select Auto or Relay only on viewer. Do not reuse tickets.',wraplength=620).grid(row=10,column=0,columnspan=3,sticky='w',pady=4)
    relay_grants={}
    def relay_pair(role):
        from relay_client import origin
        return (origin(get('relay_service')),certificate(get('h_cert' if role=='host' else 'v_cert')),certificate(get('trust_viewer_cert' if role=='host' else 'viewer_cert')))
    def account_relay(role):
        try:
            from relay_client import origin,account_ticket
            url=origin(get('relay_service'));native=existing(get('native'),'Native executable')
            host_path=get('h_cert' if role=='host' else 'v_cert')
            viewer_path=get('trust_viewer_cert' if role=='host' else 'viewer_cert')
            host=certificate(host_path);viewer=certificate(viewer_path)
            key=existing(get('h_key' if role=='host' else 'viewer_key'),'Private device key')
            if not messagebox.askyesno('Authorize account relay','Trust this relay service with your account access token?\n'+url+'\nHost: '+host+'\nViewer: '+viewer+'\nVerify both fingerprints independently. View only; pairing token still required.',parent=root):return
            def work():
                ticket=account_ticket(url,cloud_account.access_token(),host,viewer,role,native,key)
                return (ticket,(url,host,viewer),time.monotonic()+45)
            cloud_work('relay_'+role,work)
        except Exception as e:messagebox.showerror('Relay setup',str(e),parent=root)
    account_host=ttk.Button(routing,text='Allocate for approved viewer',command=lambda:account_relay('host'));account_host.grid(row=11,column=0,sticky='ew',pady=4)
    account_viewer=ttk.Button(routing,text='Claim approved relay invitation',command=lambda:account_relay('viewer'));account_viewer.grid(row=11,column=1,sticky='ew',pady=4)
    diagnostics=panel('Diagnostics')
    log=tk.Text(diagnostics,height=16,bg='#101a26',fg='#c4e1ef',wrap='word',state='disabled');log.grid(row=0,column=0,columnspan=3,sticky='nsew')
    diagnostics.rowconfigure(0,weight=1)
    def append(line):
        log.configure(state='normal');log.insert('end',line+'\n')
        if int(log.index('end-1c').split('.')[0])>250:log.delete('1.0','30.0')
        log.see('end');log.configure(state='disabled')
    def get(k):return vars[k].get()
    def options(mode):
        common=dict(native=get('native'),opus_library=get('opus_library'),volume=int(get('volume')),av_sync=get('av_sync'))
        if mode=='host':
            if get('host_relay_enabled'):
                if get('relay_service'):common.update(relay_service=get('relay_service'),relay_ticket=get('host_relay_ticket'))
                else:common.update(relay_server=get('relay_server'),relay_config=get('host_relay_config'))
            return Options(**common,address=get('h_address'),cert=get('h_cert'),key=get('h_key'),source=get('source'),profile=get('h_profile'),encoder=get('encoder'),adaptive=get('adaptive'),control=get('h_control'),recover=get('h_recover'),gamepad_dll=get('gamepad_dll'),audio=get('h_audio'),audio_source=get('audio_source'),audio_device=get('audio_device'),screen_device=get('screen_device'),trust_viewer_cert=get('trust_viewer_cert'))
        if get('relay_mode')!='direct':
            if get('relay_service'):common.update(relay_service=get('relay_service'),relay_ticket=get('viewer_relay_ticket'),relay_mode=get('relay_mode'))
            else:common.update(relay_server=get('relay_server'),relay_config=get('viewer_relay_config'),relay_mode=get('relay_mode'))
        return Options(**common,address=get('v_address'),cert=get('v_cert'),token=get('token'),profile=get('v_profile'),control=get('v_control'),extended=get('extended'),gamepad=get('gamepad'),recover=get('v_recover'),renderer=get('renderer'),hwdec=get('hwdec'),fullscreen=get('fullscreen'),audio=get('v_audio'),viewer_cert=get('viewer_cert'),viewer_key=get('viewer_key'))
    def start(mode):
        nonlocal host_snapshot,host_started,host_connected,loaded_until,published
        try:
            o=options(mode)
            grant=relay_grants.get(mode)
            if grant and o.relay_ticket==grant[0] and (time.monotonic()>=grant[2] or relay_pair(mode)!=grant[1] or not cloud_account.signed_in):
                vars[mode+'_relay_ticket'].set('');relay_grants.pop(mode,None);raise ValueError('Relay approval changed or expired; request again.')
            args,env=build(o,mode)
            if mode=='host':
                consent='Start '+o.source+' sharing on '+o.address+'?'
                if o.trust_viewer_cert:consent+='\nRequire approved viewer fingerprint: '+certificate(o.trust_viewer_cert)
                if o.relay_server or o.relay_service:consent+='\nUse the explicitly configured relay as an additional encrypted transport route.'
                if o.control:consent+='\nThe paired viewer can control this desktop until you stop sharing.'
                if o.audio:consent+='\nAudio capture is enabled.'
                if not messagebox.askyesno('Explicit sharing permission',consent,parent=root):return
            elif not messagebox.askyesno('Verify host identity','Confirm this SHA-256 fingerprint with the host through a trusted channel:\n\n'+certificate(o.cert),parent=root):return
            snapshot=(certificate(o.cert),certificate(o.trust_viewer_cert),o.address) if mode=='host' and o.trust_viewer_cert else None
            if grant and o.relay_ticket==grant[0] and (time.monotonic()>=grant[2] or relay_pair(mode)!=grant[1]):raise ValueError('Relay approval expired; request again.')
            session.start(args,env);relay_grants.pop(mode,None);vars['host_relay_ticket' if mode=='host' else 'viewer_relay_ticket'].set('');host_snapshot=snapshot;host_started=time.monotonic();host_connected=False;published=None;loaded_until=0
            vars['token'].set('');host_token.set('');status.set('Starting '+mode+' session…')
            append('Starting '+mode+' session (secrets omitted).')
        except Exception as e:messagebox.showerror('Cannot start',str(e),parent=root)
    def identity():
        nonlocal identity_busy
        try:
            native=existing(get('native'),'Native executable')
            base=filedialog.askdirectory(parent=root,title='Choose a private parent directory for a new identity')
            if not base:return
            folder=pathlib.Path(base)/('confluence-identity-'+os.urandom(5).hex());folder.mkdir(mode=0o700)
            cert=folder/'host-cert.der';key=folder/'host-key.der';identity_busy=True
            def work():
                try:
                    subprocess.run([native,'--generate-identity','--cert',str(cert),'--key',str(key)],check=True,capture_output=True,timeout=15)
                    identity_results.put((str(cert),str(key),None))
                except Exception as e:identity_results.put((None,None,str(e)))
            threading.Thread(target=work,daemon=True).start()
        except Exception as e:messagebox.showerror('Identity error',str(e),parent=root)
    make_identity=ttk.Button(host,text='Create New Host Identity',command=identity);make_identity.grid(row=11,column=0,columnspan=3,sticky='w',pady=6)
    host_button=ttk.Button(host,text='Start Sharing',command=lambda:start('host'));host_button.grid(row=12,column=0,columnspan=3,sticky='ew',pady=4)
    viewer_button=ttk.Button(join,text='Connect',command=lambda:start('viewer'));viewer_button.grid(row=11,column=0,columnspan=3,sticky='ew',pady=8)
    footer=ttk.Frame(root,padding=10);footer.pack(fill='x',padx=16)
    ttk.Label(footer,textvariable=status).pack(side='left',fill='x',expand=True)
    stop_button=ttk.Button(footer,text='Stop Session',command=session.request_stop);stop_button.pack(side='right')
    def copy_token():
        if host_token.get():root.clipboard_clear();root.clipboard_append(host_token.get());status.set('Pairing token copied; share privately.')
    token_button=ttk.Button(footer,text='Copy Host Token',command=copy_token);token_button.pack(side='right',padx=5)
    def close():
        nonlocal closing
        if cloud_busy:messagebox.showinfo('Account request','Finish the account operation before closing.',parent=root);return
        cloud_account.clear()
        if update_busy:messagebox.showinfo('Preview update','Finish the update operation before closing.',parent=root);return
        if identity_busy:messagebox.showinfo('Identity creation','Finish identity generation before closing.',parent=root);return
        closing=True;session.request_stop()
        if not session.active():root.destroy()
    def tick():
        nonlocal identity_busy,update_busy,candidate,staged,cloud_busy,cloud_rows,invite_rows,published,host_snapshot,host_connected,loaded_until
        try:
            kind,value,error=cloud_events.get_nowait();cloud_busy=False
            if error:cloud_status.set('Account operation failed: '+error)
            elif kind=='list':
                cloud_rows=value;cloud_list.delete(0,'end')
                for row in cloud_rows:cloud_list.insert('end',row['display_name']+' · '+row['public_key_fingerprint'][:16])
                cloud_status.set(str(len(cloud_rows))+' active public certificates. Private-key proof occurs during mutual TLS.')
            elif kind in ('relay_host','relay_viewer'):
                role=kind.split('_')[1];ticket,pair,deadline=value
                try:matches=relay_pair(role)==pair
                except Exception:matches=False
                if not matches or time.monotonic()>=deadline:
                    cloud_status.set('Relay approval changed or expired; request again.')
                else:
                    relay_grants[role]=(ticket,pair,deadline);vars[role+'_relay_ticket'].set(ticket)
                    if role=='host':vars['host_relay_enabled'].set(True)
                    else:vars['relay_mode'].set('relay-only')
                    cloud_status.set('One-time role ticket loaded. Start within 45 seconds; pairing token still required.')
                    status.set('Relay ticket ready · '+role)
            elif kind=='invite_publish':published=value;invite_status.set('Invitation published for up to 45 seconds.');cloud_status.set('Invitation published.')
            elif kind=='invite_cancel':published=None;invite_status.set('Invitation removed from discovery.')
            elif kind=='invite_list':
                invite_rows=value;invite_list.delete(0,'end')
                for row in invite_rows:invite_list.insert('end',row['host_name']+' · '+row['host_fingerprint'][:16])
                invite_status.set(str(len(invite_rows))+' pending invitations.')
            elif kind=='invite_claim':
                vars['v_cert'].set(value['cert']);vars['v_address'].set(value['address']);vars['token'].set(value['token']);loaded_until=time.monotonic()+20
                invite_rows=[];invite_list.delete(0,'end');invite_status.set('Invitation loaded. Connect now, before the host pairing window closes.');notebook.select(join)
            elif kind=='logout':
                cloud_status.set('Signed out.');relay_grants.clear();vars['host_relay_ticket'].set('');vars['viewer_relay_ticket'].set('');invite_rows=[];invite_list.delete(0,'end');published=None
                if loaded_until:vars['token'].set('');loaded_until=0
            else:vars[kind].set(value);cloud_status.set('Public certificate pinned locally. Connection still requires pairing and explicit approval.')
            if not cloud_account.signed_in:cloud_rows=[];cloud_list.delete(0,'end')
        except queue.Empty:pass
        try:
            kind,value,error=update_events.get_nowait();update_busy=False
            if error:update_status.set('Update failed: '+error)
            elif kind=='check':candidate=value;update_status.set('Update available: '+value['tag'] if value else 'No newer compatible preview found.')
            else:staged=value;candidate=None;update_status.set('Preview staged and self-test passed. Launch when ready; old version preserved.')
        except queue.Empty:pass
        if FROZEN and get('auto_update_check') and not session.active() and not update_busy and not identity_busy and time.monotonic()-last_check>=3600:check_updates()
        while True:
            try:
                line=session.messages.get_nowait();append(line)
                if line.startswith('CONNECTED ') and host_snapshot:host_connected=True
            except queue.Empty:break
        token=session.take_token()
        if token and session.active():host_token.set(token);status.set('Host ready · share certificate and pairing token privately.')
        try:
            cert,key,error=identity_results.get_nowait();identity_busy=False
            if error:messagebox.showerror('Identity creation failed',error,parent=root)
            else:vars['h_cert'].set(cert);vars['h_key'].set(key);append('New local host identity created. Protect the private directory.')
        except queue.Empty:pass
        result=session.poll()
        if result is not None:
            code,forced=result;host_token.set('');status.set('Session ended'+(' · forced shutdown; verify host input released' if forced else ' · code '+str(code)))
            append(status.get());host_snapshot=None;host_connected=False
            if published and cloud_account.signed_in and not cloud_busy:cancel_invitation()
        if loaded_until and time.monotonic()>=loaded_until:
            vars['token'].set('');loaded_until=0;invite_status.set('Loaded invitation cleared. Request a fresh host session.')
        active=session.active()
        for button in (host_button,viewer_button,make_identity):button.configure(state='disabled' if active or identity_busy or update_busy or cloud_busy or closing else 'normal')
        for role,grant in list(relay_grants.items()):
            if time.monotonic()>=grant[2] or not cloud_account.signed_in:
                if get(role+'_relay_ticket')==grant[0]:vars[role+'_relay_ticket'].set('')
                relay_grants.pop(role,None)
        for button in (account_host,account_viewer):button.configure(state='normal' if cloud_account.signed_in and not (active or cloud_busy or identity_busy or update_busy or closing) else 'disabled')
        for button,need in cloud_buttons:button.configure(state='normal' if not (active or cloud_busy or identity_busy or update_busy or closing) and cloud_account.signed_in==need else 'disabled')
        invite_ready=cloud_account.signed_in and not (cloud_busy or identity_busy or update_busy or closing)
        publish_button.configure(state='normal' if invite_ready and active and host_snapshot and host_token.get() and not host_connected and not published and time.monotonic()-host_started<=35 else 'disabled')
        cancel_button.configure(state='normal' if invite_ready and published else 'disabled')
        for button in (invite_refresh,invite_claim):button.configure(state='normal' if invite_ready and not active else 'disabled')
        available=FROZEN and not active and not update_busy and not identity_busy and not cloud_busy and not closing
        for button in (check_button,rollback_button):button.configure(state='normal' if available else 'disabled')
        install_button.configure(state='normal' if available and candidate else 'disabled')
        launch_button.configure(state='normal' if available and staged else 'disabled')
        stop_button.configure(state='normal' if active and session.stop_at is None else 'disabled')
        token_button.configure(state='normal' if active and host_token.get() else 'disabled')
        if active and session.stop_at is not None:status.set('Stopping session…')
        if closing and not active:root.destroy();return
        root.after(100,tick)
    root.protocol('WM_DELETE_WINDOW',close);tick();root.mainloop()

def package_self_test():
    import tkinter
    # Validate bundled Tcl without depending on a display server.
    assert tkinter.Tcl().eval('expr {2+2}')=='4'
    native=existing(str(DEFAULT_NATIVE),'Bundled native transport')
    subprocess.run(media_command(['--help']),check=True,capture_output=True,timeout=15)
    with tempfile.TemporaryDirectory(prefix='confluence-package-test-') as td:
        cert=pathlib.Path(td)/'cert.der';key=pathlib.Path(td)/'key.der'
        subprocess.run([native,'--generate-identity','--cert',str(cert),'--key',str(key)],check=True,capture_output=True,timeout=15)
        session=Session()
        try:
            session.start(['--serve','--native',native,'--bind','127.0.0.1:0','--cert',str(cert),'--key',str(key),'--source','synthetic','--encoder','mjpeg','--fps','20','--width','320','--recover'],{})
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                if session.take_token():break
                if session.poll() is not None:raise RuntimeError('Packaged host exited during startup')
                time.sleep(.1)
            else:raise RuntimeError('Packaged host startup timed out')
            session.request_stop();deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                result=session.poll()
                if result is not None:
                    if result!=(0,False):raise RuntimeError('Packaged host did not shut down gracefully')
                    break
                time.sleep(.1)
            else:raise RuntimeError('Packaged host shutdown timed out')
        finally:
            session.request_stop()
            deadline=time.monotonic()+24
            while session.active() and time.monotonic()<deadline:session.poll();time.sleep(.1)
    print('PASS: packaged Tcl, media worker, native identity and host start/stop')

def entry():
    # PyInstaller's process-local library search path must not leak into system
    # FFmpeg/mpv/native processes. Import bundled Tk/media modules first.
    import media
    import tkinter
    if FROZEN:
        if sys.platform.startswith('linux'):
            original=os.environ.get('LD_LIBRARY_PATH_ORIG')
            if original is None:os.environ.pop('LD_LIBRARY_PATH',None)
            else:os.environ['LD_LIBRARY_PATH']=original
        elif os.name=='nt':
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
    if len(sys.argv)>1 and sys.argv[1]=='--media-worker':
        sys.argv.pop(1);media.main()
    elif sys.argv[1:]==['--handheld']:
        if not sys.platform.startswith('linux'):raise SystemExit('Handheld launcher requires Linux')
        from handheld import run
        run(DEFAULT_NATIVE,build,Options,Session,certificate)
    elif sys.argv[1:]==['--pi']:
        if not sys.platform.startswith('linux'):raise SystemExit('Raspberry Pi mode requires Linux')
        main(pi=True)
    elif sys.argv[1:]==['--pi-self-test']:
        from pi_support import self_test
        self_test()
    elif sys.argv[1:]==['--handheld-self-test']:
        from handheld import self_test
        self_test()
    elif sys.argv[1:]==['--self-test']:package_self_test()
    elif sys.argv[1:]==['--version']:print('Confluence 0.1.0-alpha')
    elif len(sys.argv)>1:raise SystemExit('Unsupported launcher argument')
    else:main()

if __name__=='__main__':entry()

