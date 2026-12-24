"""Exact existing app fixture only. No real capture, input injection or external session.
Restricted UI automation is local to disposable runner's own app windows and dialogs.
No fixture key/token is printed or exported."""
import ctypes as C
from ctypes import wintypes as W
import hashlib,json,os,pathlib,re,socket,struct,subprocess,sys,tempfile,time, traceback
from contextlib import contextmanager

SRC=pathlib.Path(os.environ["CONFLUENCE_EXACT_SOURCE"])
INSTALL=pathlib.Path(os.environ["CONFLUENCE_TEST_INSTALL"])
OUT=pathlib.Path(os.environ["RUNNER_TEMP"])/"confluence-synthetic-evidence"
OUT.mkdir(exist_ok=True)
SOURCE="1fb3d789d562aaf98f43e2eed55ea7900b0a26d9"
K=C.windll.kernel32; A=C.windll.advapi32; U=C.windll.user32; G=C.windll.gdi32
# Declare all pointer-bearing Win32 calls explicitly for x64.
K.GetCurrentProcess.restype=W.HANDLE
K.GetConsoleWindow.restype=W.HWND
K.CloseHandle.argtypes=[W.HANDLE]
K.LocalFree.argtypes=[C.c_void_p]
K.GlobalLock.argtypes=[W.HGLOBAL]
K.GlobalUnlock.argtypes=[W.HGLOBAL]
K.WaitForSingleObject.argtypes=[W.HANDLE,W.DWORD]
K.TerminateProcess.argtypes=[W.HANDLE,W.UINT]
K.GetExitCodeProcess.argtypes=[W.HANDLE,C.POINTER(W.DWORD)]
A.GetLengthSid.argtypes=[C.c_void_p]
A.GetSidSubAuthorityCount.argtypes=[C.c_void_p]
A.GetSidSubAuthority.argtypes=[C.c_void_p,W.DWORD]
A.OpenProcessToken.argtypes=[W.HANDLE,W.DWORD,C.POINTER(W.HANDLE)]
A.GetTokenInformation.argtypes=[W.HANDLE,W.DWORD,C.c_void_p,W.DWORD,C.POINTER(W.DWORD)]
A.SetTokenInformation.argtypes=[W.HANDLE,W.DWORD,C.c_void_p,W.DWORD]
A.CheckTokenMembership.argtypes=[W.HANDLE,C.c_void_p,C.POINTER(W.BOOL)]
U.GetForegroundWindow.restype=W.HWND
U.GetDlgItem.restype=W.HWND
U.GetDlgItem.argtypes=[W.HWND,C.c_int]
U.GetWindowThreadProcessId.argtypes=[W.HWND,C.POINTER(W.DWORD)]
U.GetWindowTextLengthW.argtypes=[W.HWND]
U.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,C.c_int]
U.SendMessageTimeoutW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM,W.UINT,W.UINT,C.POINTER(C.c_size_t)]
U.IsWindowVisible.argtypes=[W.HWND]
U.IsWindow.argtypes=[W.HWND]
U.SetForegroundWindow.argtypes=[W.HWND]
U.ShowWindow.argtypes=[W.HWND,C.c_int]
U.ClientToScreen.argtypes=[W.HWND,C.POINTER(W.POINT)]
U.GetClientRect.argtypes=[W.HWND,C.POINTER(W.RECT)]
U.GetDC.argtypes=[W.HWND]
U.ReleaseDC.argtypes=[W.HWND,W.HDC]
U.SendMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM]
U.PostMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM]
U.SetWindowPos.argtypes=[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT]
U.OpenClipboard.argtypes=[W.HWND]
U.SetClipboardData.argtypes=[W.UINT,W.HANDLE]
G.GetPixel.argtypes=[W.HDC,C.c_int,C.c_int]
CLIP_HWND=None
K.OpenProcess.restype=W.HANDLE
K.GlobalAlloc.restype=W.HGLOBAL
K.GlobalLock.restype=C.c_void_p
U.GetClipboardData.restype=W.HANDLE
U.SetClipboardData.restype=W.HANDLE
U.GetDC.restype=W.HDC
G.GetPixel.restype=W.DWORD
class SIDATTR(C.Structure):
    _fields_=[("Sid",C.c_void_p),("Attributes",W.DWORD)]
class STARTUP(C.Structure):
    _fields_=[("cb",W.DWORD),("lpReserved",W.LPWSTR),("lpDesktop",W.LPWSTR),("lpTitle",W.LPWSTR),("dwX",W.DWORD),("dwY",W.DWORD),("dwXSize",W.DWORD),("dwYSize",W.DWORD),("dwXCountChars",W.DWORD),("dwYCountChars",W.DWORD),("dwFillAttribute",W.DWORD),("dwFlags",W.DWORD),("wShowWindow",W.WORD),("cbReserved2",W.WORD),("lpReserved2",C.c_void_p),("hStdInput",W.HANDLE),("hStdOutput",W.HANDLE),("hStdError",W.HANDLE)]
class PROC(C.Structure):
    _fields_=[("hProcess",W.HANDLE),("hThread",W.HANDLE),("dwProcessId",W.DWORD),("dwThreadId",W.DWORD)]
A.CreateRestrictedToken.argtypes=[W.HANDLE,W.DWORD,W.DWORD,C.POINTER(SIDATTR),W.DWORD,C.c_void_p,W.DWORD,C.c_void_p,C.POINTER(W.HANDLE)]
A.CreateProcessAsUserW.argtypes=[W.HANDLE,W.LPCWSTR,W.LPWSTR,C.c_void_p,C.c_void_p,W.BOOL,W.DWORD,C.c_void_p,W.LPCWSTR,C.POINTER(STARTUP),C.POINTER(PROC)]
def ck(ok,where):
    if not ok:raise RuntimeError(where+" Win32 error "+str(K.GetLastError()))
def sid(s):
    p=C.c_void_p();ck(A.ConvertStringSidToSidW(s,C.byref(p)),"SID");return p
def token(process=None):
    h=W.HANDLE();ck(A.OpenProcessToken(process or K.GetCurrentProcess(),0x0008,C.byref(h)),"OpenProcessToken");return h
def token_info(h):
    n=W.DWORD();A.GetTokenInformation(h,25,None,0,C.byref(n));buf=C.create_string_buffer(n.value)
    ck(A.GetTokenInformation(h,25,buf,n,C.byref(n)),"Integrity")
    sa=C.cast(buf,C.POINTER(SIDATTR)).contents
    A.GetSidSubAuthorityCount.restype=C.POINTER(C.c_ubyte)
    A.GetSidSubAuthority.restype=C.POINTER(W.DWORD)
    rid=A.GetSidSubAuthority(sa.Sid,A.GetSidSubAuthorityCount(sa.Sid)[0]-1)[0]
    e=W.DWORD();ck(A.GetTokenInformation(h,20,C.byref(e),C.sizeof(e),C.byref(n)),"Elevation")
    return {"integrity_rid":rid,"elevated":bool(e.value)}
def effective_nonadmin():
    h=token();info=token_info(h);K.CloseHandle(h)
    admin=sid("S-1-5-32-544");member=W.BOOL();ck(A.CheckTokenMembership(None,admin,C.byref(member)),"Admin membership");K.LocalFree(admin)
    info["effective_administrator"]=bool(member.value)
    assert not member.value and info["integrity_rid"]<=8192 and not info["elevated"],info
    return info
def launch_restricted():
    h=W.HANDLE();ck(A.OpenProcessToken(K.GetCurrentProcess(),0x000f01ff,C.byref(h)),"Parent token")
    admin=sid("S-1-5-32-544");sids=(SIDATTR*1)(SIDATTR(admin,0));restricted=W.HANDLE()
    ck(A.CreateRestrictedToken(h,1,1,sids,0,None,0,None,C.byref(restricted)),"Restricted token")
    medium=sid("S-1-16-8192");sa=SIDATTR(medium,0x20)
    ck(A.SetTokenInformation(restricted,25,C.byref(sa),C.sizeof(sa)+A.GetLengthSid(medium)),"Medium integrity")
    info=token_info(restricted)
    assert info["integrity_rid"]<=8192 and not info["elevated"],info
    startup=STARTUP();startup.cb=C.sizeof(startup);startup.lpDesktop="winsta0\\default";pi=PROC()
    cmd=C.create_unicode_buffer(subprocess.list2cmdline([sys.executable,str(pathlib.Path(__file__).resolve()),"--child"]))
    ck(A.CreateProcessAsUserW(restricted,None,cmd,None,None,False,0,None,None,C.byref(startup),C.byref(pi)),"Launch non-elevated fixture")
    for p in (h,restricted,pi.hThread):K.CloseHandle(p)
    for p in (admin,medium):K.LocalFree(p)
    wait=K.WaitForSingleObject(pi.hProcess,26*60*1000)
    if wait!=0:K.TerminateProcess(pi.hProcess,1);raise RuntimeError("Restricted fixture timed out")
    code=W.DWORD();ck(K.GetExitCodeProcess(pi.hProcess,C.byref(code)),"Exit status");K.CloseHandle(pi.hProcess)
    summary=OUT/"result.json"
    if summary.exists():print(summary.read_text(),flush=True)
    if code.value:raise RuntimeError("Non-elevated qualification failed, held")
def sha(p):return hashlib.file_digest(pathlib.Path(p).open("rb"),"sha256").hexdigest()
def run(args,timeout=60,**kw):
    return subprocess.run([str(a) for a in args],check=True,timeout=timeout,**kw)
def bounded(fn,seconds=15):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        v=fn()
        if v:return v
        time.sleep(.15)
    raise RuntimeError("Timed out awaiting exact fixture condition")
def text(hwnd):
    size=U.GetWindowTextLengthW(hwnd);b=C.create_unicode_buffer(size+1);U.GetWindowTextW(hwnd,b,len(b));return b.value
def control_text(hwnd):
    n=C.c_size_t()
    if not U.SendMessageTimeoutW(hwnd,0x000e,0,0,2,1000,C.byref(n)) or n.value>4096:return ""
    b=C.create_unicode_buffer(n.value+1);out=C.c_size_t()
    if not U.SendMessageTimeoutW(hwnd,0x000d,len(b),C.addressof(b),2,1000,C.byref(out)):return ""
    return b.value
def pid(hwnd):
    p=W.DWORD();U.GetWindowThreadProcessId(hwnd,C.byref(p));return p.value
def windows(parent=None):
    out=[];cb=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)(lambda h,l:(out.append(h),True)[1])
    if parent:U.EnumChildWindows(parent,cb,0)
    else:U.EnumWindows(cb,0)
    return out
def top(process,title):
    matches=[h for h in windows() if U.IsWindowVisible(h) and pid(h)==process and text(h)==title]
    return matches[0] if len(matches)==1 else None
def fg(hwnd):
    U.ShowWindow(hwnd,9);U.SetForegroundWindow(hwnd);time.sleep(.1)
    # Only interact with this fixture-owned window; fail closed if focus unavailable.
    assert U.GetForegroundWindow()==hwnd,"Fixture UI focus unavailable"
def bounds(hwnd):
    p=W.POINT(0,0);ck(U.ClientToScreen(hwnd,C.byref(p)),"Window origin")
    r=W.RECT();ck(U.GetClientRect(hwnd,C.byref(r)),"Window bounds")
    return p.x,p.y,r.right,r.bottom
def click(hwnd,xy):
    global CLIP_HWND
    CLIP_HWND=hwnd
    fg(hwnd);x,y,w,h=bounds(hwnd);a,b=xy
    assert 0<a<w and 0<b<h and x+a<U.GetSystemMetrics(0) and y+b<U.GetSystemMetrics(1),"Fixture controls unavailable in visible bounds"
    U.SetCursorPos(x+a,y+b);U.mouse_event(2,0,0,0,0);U.mouse_event(4,0,0,0,0);time.sleep(.15)
def key(v,modifier=None):
    if modifier:U.keybd_event(modifier,0,0,0)
    U.keybd_event(v,0,0,0);U.keybd_event(v,0,2,0)
    if modifier:U.keybd_event(modifier,0,2,0)
def clip_set(s):
    raw=(s+"\0").encode("utf-16-le")
    ck(U.OpenClipboard(CLIP_HWND or K.GetConsoleWindow()),"Clipboard open")
    try:
        ck(U.EmptyClipboard(),"Clipboard clear");h=K.GlobalAlloc(2,len(raw));ck(h,"Clipboard alloc")
        p=K.GlobalLock(h);ck(p,"Clipboard lock");C.memmove(p,raw,len(raw));K.GlobalUnlock(h)
        ck(U.SetClipboardData(13,h),"Clipboard set")
    finally:U.CloseClipboard()
def clip_get():
    if not U.OpenClipboard(CLIP_HWND or K.GetConsoleWindow()):return ""
    try:
        h=U.GetClipboardData(13)
        if not h:return ""
        p=K.GlobalLock(h)
        try:return C.wstring_at(p) if p else ""
        finally:
            if p:K.GlobalUnlock(h)
    finally:U.CloseClipboard()
def fill(hwnd,xy,value):
    click(hwnd,xy);key(0x41,0x11);clip_set(str(value));key(0x56,0x11);time.sleep(.1)
def dialog(process,title,expected,yes):
    h=bounded(lambda:top(process,title));labels=[(text(c) or control_text(c)).replace("\r\n","\n") for c in windows(h)]
    assert expected in labels,"Unexpected consent wording, no acceptance"
    assert not any("can control" in l or "Audio capture is enabled" in l or "relay as" in l for l in labels),"Unsafe consent scope"
    b=U.GetDlgItem(h,6 if yes else 7);ck(b,"Explicit consent button")
    U.SendMessageW(b,0x00f5,0,0)
    bounded(lambda:not U.IsWindow(h))
def probe_geometry():
    """Read actual current Tk geometry from exact source in own no-session fixture."""
    sys.path.insert(0,str(SRC/"native"))
    import tkinter as tk
    import desktop
    original=tk.Tk.mainloop
    output={}
    def hook(root,*args,**kwargs):
        root.update_idletasks();root.update()
        xx,yy=root.winfo_rootx(),root.winfo_rooty()
        def pos(w):
            return [w.winfo_rootx()-xx+w.winfo_width()//2,w.winfo_rooty()-yy+w.winfo_height()//2]
        nb=next(w for w in root.winfo_children() if w.winfo_class()=="TNotebook")
        tabs={}
        for tid in nb.tabs():
            label=nb.tab(tid,"text")
            if label not in ("Host","Connect"):continue
            nb.select(tid);root.update_idletasks()
            p=root.nametowidget(tid);fields={}
            for w in p.winfo_children():
                g=w.grid_info()
                if not g:continue
                if w.winfo_class()=="TEntry" and g["column"]==1:fields["entry"+str(g["row"])]=pos(w)
                if w.winfo_class()=="TCombobox":fields["combo"+str(g["row"])]=pos(w)
                if w.winfo_class()=="TButton" and w.cget("text") in ("Start Sharing","Connect"):fields[w.cget("text")]=pos(w)
            tabs[label]=fields
        nb.select(nb.tabs()[0]);root.update_idletasks()
        # Determine tab centers using native notebook identify, not guessed clicks.
        for label in ("Host","Connect"):
            idx=next(i for i,t in enumerate(nb.tabs()) if nb.tab(t,"text")==label)
            # Notebook tab bbox is not exposed by ttk; scan via index @x,y.
            for y in range(2,60,2):
                hits=[]
                for x in range(2,nb.winfo_width(),2):
                    try:
                        if nb.index("@%d,%d"%(x,y))==idx:hits.append(x)
                    except tk.TclError:pass
                if hits:
                    tabs[label]["tab"]=[nb.winfo_rootx()-xx+hits[len(hits)//2],nb.winfo_rooty()-yy+y];break
            assert "tab" in tabs[label]
        footer={}
        for p in root.winfo_children():
            for w in p.winfo_children():
                if w.winfo_class()=="TButton" and w.cget("text") in ("Copy Host Token","Stop Session"):
                    footer[w.cget("text")]=pos(w)
        output.update(tabs=tabs,footer=footer,size=[root.winfo_width(),root.winfo_height()])
        root.destroy()
    tk.Tk.mainloop=hook
    try:desktop.main()
    finally:tk.Tk.mainloop=original;sys.path.pop(0)
    assert set(output["footer"])=={"Copy Host Token","Stop Session"}
    return output
def ui_start(exe):
    p=subprocess.Popen([str(exe)],cwd=INSTALL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        h=bounded(lambda:top(p.pid,"Confluence | Desktop"),25)
        ph=K.OpenProcess(0x1000,False,p.pid);ck(ph,"Inspect installed application token");th=token(ph)
        inf=token_info(th);K.CloseHandle(th);K.CloseHandle(ph)
        assert inf["integrity_rid"]<=8192 and not inf["elevated"],inf
        return p,h
    except: p.terminate();p.wait(10);raise
def udp_free(port):
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        try:s.bind(("127.0.0.1",port));return True
        except OSError:return False
def close_ui(p,h):
    if p.poll() is None:
        U.PostMessageW(h,0x0010,0,0)
        assert p.wait(25)==0
def descendants(pid0):
    # Read only own runner fixture processes. No credentials or command lines logged.
    q=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command","Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name | ConvertTo-Json -Compress"],capture_output=True,text=True,timeout=15,check=True)
    records=json.loads(q.stdout);ids={pid0};result=[]
    for _ in range(10):
        changed=False
        for x in records:
            if x["ParentProcessId"] in ids and x["ProcessId"] not in ids:
                ids.add(x["ProcessId"]);result.append(x);changed=True
        if not changed:break
    return result
def assert_fixture_commands(pid0,role,addr):
    ds=descendants(pid0);lines=[]
    for rec in ds:
        p=int(rec["ProcessId"])
        res=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command","(Get-CimInstance Win32_Process -Filter 'ProcessId="+str(p)+"').CommandLine"],capture_output=True,text=True,timeout=15,check=True)
        lines.append(res.stdout)
    workers=[line for line in lines if "--media-worker" in line]
    assert len(workers)==1
    cmd=workers[0]
    assert addr in cmd and ("--serve" if role=="host" else "--view") in cmd
    assert not any(flag in cmd for flag in ("--allow-screen-capture","--allow-input","--control","--audio","--relay-server","--relay-config","--relay-service"))
    if role=="host":
        assert "--source synthetic" in cmd or '--source "synthetic"' in cmd
        assert any("testsrc2" in line and "gdigrab" not in line for line in lines)
    else:
        assert any("ffplay" in line.lower() and "-an" in line for line in lines)
def synthetic_pixels(hwnd):
    # Sample only fixture FFplay window's own client DC, never desktop/screen capture.
    x,y,w,h=bounds(hwnd)
    if w<100 or h<100:return False
    dc=U.GetDC(hwnd)
    if not dc:return False
    try:
        colors={G.GetPixel(dc,i*w//9,j*h//9) for i in range(1,9) for j in range(1,9)}
        colors.discard(0xffffffff)
        vivid=[c for c in colors if max(c&255,(c>>8)&255,(c>>16)&255)-min(c&255,(c>>8)&255,(c>>16)&255)>80]
        return len(vivid)>=4
    finally:U.ReleaseDC(hwnd,dc)
def child():
    proof={"source":SOURCE,"checks":[]}
    path=OUT/"result.json"
    installed=False;apps=[]
    def mark(s):
        proof["checks"].append(s);path.write_text(json.dumps(proof,indent=2))
    try:
        proof["restricted"]=effective_nonadmin();mark("non-elevated effective non-admin medium-integrity test identity")
        assert run(["git","-C",SRC,"rev-parse","HEAD"],capture_output=True,text=True).stdout.strip()==SOURCE
        buildlog=OUT/"build.log"
        try:
            with buildlog.open("w",encoding="utf-8") as log:
                run([sys.executable,SRC/"distbuild"/"build.py","--expected-arch","x64","--installer"],timeout=1000,stdout=log,stderr=subprocess.STDOUT,cwd=SRC)
        except Exception:
            tail=buildlog.read_text(encoding="utf-8",errors="replace").splitlines()[-24:]
            proof["build_tail"]=[re.sub(r"(?i)[0-9a-f]{64}","[redacted]",line) for line in tail]
            raise
        setup=SRC/"release-out"/"Confluence-0.1.0-alpha-windows-x64-setup.exe"
        assert setup.is_file()
        proof["installer"]={"bytes":setup.stat().st_size,"sha256":sha(setup)}
        sig=run(["powershell.exe","-NoProfile","-Command","(Get-AuthenticodeSignature -LiteralPath '"+str(setup).replace("'","''")+"').Status"],capture_output=True,text=True).stdout.strip()
        assert sig=="NotSigned";proof["installer"]["authenticode"]=sig
        mark("exact current source package built and packaged synthetic self-test passed")
        assert not INSTALL.exists()
        run([setup,"/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/SP-","/NOICONS","/DIR="+str(INSTALL)],timeout=180)
        installed=True
        exe=INSTALL/"Confluence.exe";native=INSTALL/"confluence-native-probe.exe"
        assert exe.is_file() and native.is_file() and (INSTALL/"unins000.exe").is_file()
        assert json.loads((INSTALL/"BUILD.json").read_text())["commit"]==SOURCE
        assert run([exe,"--version"],capture_output=True,text=True).stdout.strip()=="Confluence 0.1.0-alpha"
        mark("actual per-user installer, exact installed build identity and launch version")
        # Separate actual native packaged synthetic byte-for-byte fixture, no real capture.
        with tempfile.TemporaryDirectory(prefix="cf-test-fixture-") as td:
            d=pathlib.Path(td);hc=d/"host.der";hk=d/"host.key";wc=d/"wrong.der";wk=d/"wrong.key"
            for cert,keypath in ((hc,hk),(wc,wk)):
                run([native,"--generate-identity","--cert",cert,"--key",keypath],capture_output=True)
            a=sha(hc);wrong=sha(wc);assert a!=wrong
            video_fixture=d/"synthetic-local.mjpeg"
            media=run([exe,"--media-worker","--native",native,"--source","synthetic","--fps","12","--width","320","--count","3","--output",video_fixture],timeout=60,capture_output=True,text=True)
            assert "PASS: 3 captured frames recovered byte-for-byte over local QUIC" in media.stdout
            raw=video_fixture.read_bytes()
            assert raw.count(b"\xff\xd8")==3 and raw.count(b"\xff\xd9")==3
            proof["synthetic_bytes"]={"frames":3,"bytes":len(raw),"sha256":sha(video_fixture)}
            mark("actual installed media worker recovered three original synthetic frames byte-for-byte over loopback QUIC")
            # Use source-derived exact widget positions; no app code or credentials changed.
            g=probe_geometry()
            hp,hh=ui_start(exe);apps.append((hp,hh))
            vp,vh=ui_start(exe);apps.append((vp,vh))
            for h in (hh,vh):
                U.SetWindowPos(h,None,10,10,0,0,0x0001|0x0010)
                assert list(bounds(h)[2:])==g["size"],"Installed GUI geometry differs; no coordinate interaction"
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
                sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
            addr="127.0.0.1:"+str(port)
            host=g["tabs"]["Host"];view=g["tabs"]["Connect"];footer=g["footer"]
            for field,val in (("entry0",addr),("entry1",hc),("entry2",hk)):fill(hh,host[field],val)
            click(hh,host["combo6"]);key(0x24);key(0x28);key(0x0d)
            click(hh,host["Start Sharing"])
            dialog(hp.pid,"Explicit sharing permission","Start synthetic sharing on "+addr+"?",False)
            assert udp_free(port) and not descendants(hp.pid)
            mark("actual host consent declined; no listener/worker")
            click(hh,host["Start Sharing"])
            dialog(hp.pid,"Explicit sharing permission","Start synthetic sharing on "+addr+"?",True)
            bounded(lambda:not udp_free(port),30)
            def take():
                clip_set("");click(hh,footer["Copy Host Token"]);return clip_get() if re.fullmatch("[0-9a-fA-F]{64}",clip_get()) else None
            pairing=bounded(take,30);clip_set("")
            assert_fixture_commands(hp.pid,"host",addr)
            mark("actual host explicitly accepted synthetic-only loopback; paired token generated privately; actual FFmpeg testsrc2, no screen/audio/control/relay flags")
            # Wrong trusted certificate must fail the packaged transport itself.
            env=dict(os.environ,CONFLUENCE_TOKEN=pairing)
            bad=subprocess.run([str(native),"--view","--address",addr,"--trust-cert",str(wc)],env=env,capture_output=True,timeout=15)
            assert bad.returncode!=0 and not bad.stdout,"Wrong host certificate accepted"
            mark("exact installed native QUIC wrong host certificate rejected")
            click(vh,view["tab"])
            for field,val in (("entry0",addr),("entry1",wc),("entry2",pairing)):fill(vh,view[field],val)
            click(vh,view["Connect"])
            dialog(vp.pid,"Verify host identity","Confirm this SHA-256 fingerprint with the host through a trusted channel:\n\n"+wrong,False)
            assert not descendants(vp.pid)
            mark("actual viewer wrong fingerprint consent declined; no worker")
            for field,val in (("entry1",hc),("entry2",pairing)):fill(vh,view[field],val)
            # Select legacy renderer (trusted external FFplay) from actual combo.
            click(vh,view["combo8"]);key(0x23);key(0x0d)
            click(vh,view["Connect"])
            dialog(vp.pid,"Verify host identity","Confirm this SHA-256 fingerprint with the host through a trusted channel:\n\n"+a,True)
            clip_set("");pairing=None;env=None
            mark("actual viewer exact fingerprint explicitly accepted")
            def player():
                ds=descendants(vp.pid)
                pp={x["ProcessId"] for x in ds if x["Name"].lower()=="ffplay.exe"}
                return next((h for h in windows() if pid(h) in pp and U.IsWindowVisible(h) and text(h)=="Confluence"),None)
            video=bounded(player,40);assert_fixture_commands(vp.pid,"viewer",addr);fg(video)
            bounded(lambda:synthetic_pixels(video),12)
            mark("actual FFplay synthetic color frames visible in fixture-owned window only")
            # Stop viewer then host; both app processes remain responsive; ports gone.
            click(vh,footer["Stop Session"]);bounded(lambda:not descendants(vp.pid),25)
            click(hh,footer["Stop Session"]);bounded(lambda:not descendants(hp.pid) and udp_free(port),25)
            close_ui(vp,vh);close_ui(hp,hh);apps.clear()
            mark("viewer and host stopped, no descendants/listener, clean close")
        run([INSTALL/"unins000.exe","/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART"],timeout=120)
        installed=False
        bounded(lambda:not (INSTALL/"Confluence.exe").exists() and not (INSTALL/"confluence-native-probe.exe").exists(),20)
        mark("actual per-user uninstaller removed app and transport")
        proof["result"]="PASS bounded local synthetic consent and viewing only; unsigned/external media dependencies, no other capability qualified"
    except Exception as e:
        proof["result"]="HOLD";proof["failure"]=type(e).__name__+": "+str(e)[:500]
        # No exception stack/args containing temporary pairing data are written.
        raise
    finally:
        try:clip_set("")
        except:pass
        for p,h in reversed(apps):
            try:close_ui(p,h)
            except:
                if p.poll() is None:p.terminate();p.wait(5)
        if installed and (INSTALL/"unins000.exe").exists():
            try:run([INSTALL/"unins000.exe","/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART"],timeout=60)
            except:pass
        path.write_text(json.dumps(proof,indent=2))
if __name__=="__main__":
    if sys.argv[1:]==["--run-restricted"]:launch_restricted()
    elif sys.argv[1:]==["--child"]:
        try:child()
        except:sys.exit(1)
    else:raise SystemExit("Explicit fixture use only")
