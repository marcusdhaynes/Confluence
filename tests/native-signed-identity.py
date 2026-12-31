"""Disposable ARM-compatible Android UI qualification. Public test certificate only.
No private app storage, credentials, messaging, device registration or remote host.
The release FLAG_SECURE is deliberately not disabled; accessible actual UI and
exact static panel evidence are used instead of private window screenshots.
"""
import os, pathlib, subprocess, time, re, json, shlex, hashlib, xml.etree.ElementTree as ET

PKG='com.somniel.confluence'
FIXTURE='org.somniel.confluence.qualification.browser'
OUT=pathlib.Path(os.environ['CONFLUENCE_QUAL_OUTPUT']);OUT.mkdir(parents=True,exist_ok=True)

def adb(*a):
    return subprocess.check_output(['adb',*a],text=True,timeout=45).strip()

def until(fn,label,timeout=90):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            v=fn()
            if v is not None and v is not False:return v
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired,ET.ParseError):
            pass
        time.sleep(.5)
    raise AssertionError('Timed out: '+label)

def nodes():
    path='/sdcard/confluence-qual-ui.xml'
    for _ in range(5):
        try:
            adb('shell','rm','-f',path);adb('shell','uiautomator','dump',path)
            return list(ET.fromstring(adb('exec-out','cat',path)).iter('node'))
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired,ET.ParseError):time.sleep(.8)
    raise AssertionError('Actual Android accessibility dump unavailable')

def find(label,items=None):
    items=nodes() if items is None else items
    cand=[n for n in items if label.casefold() in (n.get('text','').strip().casefold(),n.get('content-desc','').strip().casefold())]
    return next(iter(sorted(cand,key=lambda n:n.get('clickable')!='true')),None)

def bounds(n):
    a=list(map(int,re.findall(r'\d+',n.get('bounds',''))));return a if len(a)==4 else [0,0,0,0]

def center_visible(n,items):
    x1,y1,x2,y2=bounds(n);x,y=(x1+x2)//2,(y1+y2)//2
    if x2<=x1 or y2<=y1:return False
    # UIAutomation can report off-screen children; reject points outside the
    # actual scroll or dialog viewport, not merely the overall screen.
    containers=[d for d in items if d.get('class') in ('android.app.Dialog','android.widget.ScrollView','android.webkit.WebView')]
    same=[d for d in containers if bounds(d)[0]<=x<=bounds(d)[2] and bounds(d)[1]<=y<=bounds(d)[3]]
    if any(d.get('class')=='android.app.Dialog' for d in containers) and not any(d.get('class')=='android.app.Dialog' for d in same):return False
    if containers and not same and n.get('class') not in ('android.widget.Button','android.widget.ImageButton'):return False
    return True

def tap_node(n,items=None):
    items=nodes() if items is None else items
    assert n.get('enabled')=='true' and center_visible(n,items),'refusing invisible/disabled action'
    x1,y1,x2,y2=bounds(n);adb('shell','input','tap',str((x1+x2)//2),str((y1+y2)//2));time.sleep(.7)

def scroll(items,down=True):
    c=next((d for d in items if d.get('class')=='android.webkit.WebView'),None)
    if c is None:c=next((d for d in items if d.get('class')=='android.widget.ScrollView'),None)
    if c is None:return
    a,b,x,y=bounds(c)
    if x>a and y>b:
        first,last=b+(y-b)*3//4,b+(y-b)//4
        if not down:first,last=last,first
        adb('shell','input','swipe',str((a+x)//2),str(first),str((a+x)//2),str(last),'350')

def tap(label,timeout=60):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        items=nodes();n=find(label,items)
        if n is not None and n.get('enabled')=='true' and center_visible(n,items):tap_node(n,items);return
        scroll(items,down=label.casefold()!='cloud devices / invitations');time.sleep(.5)
    raise AssertionError('Visible enabled action unavailable: '+label)

def foreground(package):
    return package in '\n'.join(l for l in adb('shell','dumpsys','activity','activities').splitlines() if 'topResumedActivity' in l or 'mResumedActivity' in l)

def launch():
    end=time.monotonic()+120
    while time.monotonic()<end:
        items=nodes()
        if find("Pixel Launcher isn't responding",items) is not None:
            close=find('Close app',items)
            if close is not None:tap_node(close,items)
            adb('shell','am','force-stop','com.google.android.apps.nexuslauncher')
        adb('shell','am','start','-W','-n',PKG+'/.MainActivity');time.sleep(2)
        if foreground(PKG) and find('Cloud devices / invitations') is not None:return
    raise AssertionError('Actual Confluence foreground did not launch')

def export_public(name):
    # This is the application's real native synthetic keypair creation/export.
    # Only the DER public file intentionally exported via the system picker is read.
    tap('Create / Export my public certificate')
    until(lambda:foreground('com.google.android.documentsui') or foreground('com.android.documentsui'),'system public certificate export picker')
    items=nodes()
    if find('Downloads',items) is None:
        for nav in ['Show roots','Open navigation drawer','Show navigation drawer']:
            if find(nav,items) is not None:
                tap(nav);tap('Downloads');break
    items=nodes();field=next((n for n in items if n.get('class')=='android.widget.EditText'),None)
    if field is None:
        # Some DocumentsUI versions expose a filename text box after choosing Downloads.
        if find('Downloads',items) is not None:tap('Downloads')
        field=until(lambda:next((n for n in nodes() if n.get('class')=='android.widget.EditText'),None),'public export filename')
    tap_node(field);adb('shell','input','keyevent','123')
    for _ in range(len(field.get('text',''))+5):adb('shell','input','keyevent','67')
    adb('shell','input','text',name)
    until(lambda:find(name),'exact public export filename')
    tap('Save')
    until(lambda:foreground(PKG),'return after public certificate export')
    # Disposable emulator, exact chosen public DER file only.
    path='/sdcard/Download/'+name
    until(lambda:adb('shell','ls',path)==path,'exported public certificate')
    b=subprocess.check_output(['adb','exec-out','cat',path])
    assert 100<len(b)<65536 and b[0]==0x30
    return b

def capture():
    try:return json.loads(adb('shell','run-as',FIXTURE,'cat','files/launch.json'))
    except (subprocess.CalledProcessError,json.JSONDecodeError):return None

def return_cancel(nonce):
    uri=PKG+'://auth/return?nonce='+nonce+'&error=cancelled'
    adb('shell','am','start','-W','-a','android.intent.action.VIEW','-d',shlex.quote(uri),'-p',PKG)

def provider(id,label):
    tap('Cloud devices / invitations')
    until(lambda:find('Somniel Login'),'actual current native account panel')
    # Native policy fetch enables only approved providers. No personal sign-in.
    until(lambda:(lambda n:n is not None and n.get('enabled')=='true')(find(label)),label+' available',90)
    items=nodes()
    for label_text in ['Stay Logged In','Also connect my Telegram messages to Shellagram (requires Telegram approval).']:
        control=next((n for n in items if n.get('class')=='android.widget.CheckBox' and label_text.casefold() in (n.get('text','').casefold(),n.get('content-desc','').casefold())),None)
        assert control is not None and control.get('enabled')=='false'
    for message in ['Native sign-in lasts only while Confluence is foregrounded. Leaving the app clears account and device authorization.','Messaging access needs separate official Telegram approval. It is not supported by this native sign-in.']:
        assert find(message,items) is not None
    evidence=[{k:n.get(k) for k in ('class','text','content-desc','enabled','bounds')} for n in items if n.get('text') or n.get('content-desc')]
    (OUT/('provider-'+id.replace(':','-')+'-visible.json')).write_text(json.dumps(evidence,indent=2))
    adb('shell','run-as',FIXTURE,'rm','-f','files/launch.json');tap(label)
    packet=until(capture,'actual native '+id+' external browser dispatch')
    assert set(packet)=={'nonce','challenge','provider'} and packet['provider']==id
    assert re.fullmatch('[A-Za-z0-9_-]{32}',packet['nonce']) and re.fullmatch('[A-Za-z0-9_-]{43}',packet['challenge'])
    nonce=packet['nonce'];assert foreground(FIXTURE)
    return_cancel('x'*32 if nonce!='x'*32 else 'y'*32)
    time.sleep(1)
    # Unknown nonce must not consume legitimate pending state.
    return_cancel(nonce)
    until(lambda:foreground(PKG) and find('Sign-in cancelled. Reopen Somniel Login to try again.') is not None,'actual exact native cancellation')
    return_cancel(nonce);time.sleep(1)
    assert capture()==packet
    tap('Cloud devices / invitations');until(lambda:find('Somniel Login'),'guest panel after replay');adb('shell','input','keyevent','4')
    print('PASS actual external '+id+' launch, matching cancel, wrong state and replay rejection')

try:
    abi=adb('shell','getprop','ro.product.cpu.abilist')
    print('Disposable emulator ABI list:',abi)
    assert 'arm64-v8a' in abi.split(','),'Public predecessor is ARM64-only; emulator ABI unsupported'
    adb('install',os.environ['CONFLUENCE_FIXTURE_APK'])
    adb('shell','cmd','role','add-role-holder','--user','0','android.app.role.BROWSER',FIXTURE)
    assert FIXTURE in adb('shell','cmd','package','resolve-activity','--brief','-a','android.intent.action.VIEW','-d','https://marcusdhaynes.github.io/Confluence/native-auth-launch.html')
    time.sleep(3)
    adb('install',os.environ['CONFLUENCE_PREVIOUS_APK']);launch()
    before=export_public('confluence-predecessor.der')
    adb('shell','am','force-stop',PKG);launch()
    assert export_public('confluence-predecessor-restart.der')==before
    print('PASS predecessor exact public test certificate retained across restart')
    adb('shell','am','force-stop',PKG);adb('install','-r',os.environ['CONFLUENCE_CANDIDATE_APK']);launch()
    assert re.search(r'versionCode='+os.environ['CONFLUENCE_CANDIDATE_VERSION']+r'\b',adb('shell','dumpsys','package',PKG))
    assert export_public('confluence-candidate.der')==before
    adb('shell','am','force-stop',PKG);launch()
    assert export_public('confluence-candidate-restart.der')==before
    print('PASS actual in-place same-signer upgrade and exact public certificate retention; SHA256',hashlib.sha256(before).hexdigest())
    # Return to the top of the real setup after the file-picker interaction.
    adb('shell','am','force-stop',PKG);launch()
    provider('google','Continue with Google')
    provider('custom:telegram','Continue with Telegram')
    print('PASS actual signed native current provider panel, both provider dispatches and safe callback handling')
finally:
    # Synthetic accessibility labels only. Do not read private app storage or print nonce/challenge/token.
    try:
        items=nodes()
        evidence=[{k:n.get(k) for k in ('class','text','content-desc','enabled','bounds')} for n in items if n.get('text') or n.get('content-desc')]
        (OUT/'final-synthetic-ui.json').write_text(json.dumps(evidence,indent=2))
    except Exception:pass
