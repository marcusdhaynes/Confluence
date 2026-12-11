"""Run a real native desktop host against an Android emulator instrumentation test."""
import base64,os,pathlib,re,struct,subprocess,tempfile,threading,time,sys
ROOT=pathlib.Path(__file__).resolve().parent.parent
RUNNER=('com.somniel.confluence.preview' if os.getenv('CONFLUENCE_ANDROID_ISOLATED_PREVIEW')=='1' else 'com.somniel.confluence')+'.test/androidx.test.runner.AndroidJUnitRunner'
NATIVE=ROOT/'native'/'target'/'release'/'confluence-native-probe'
def main():
    with tempfile.TemporaryDirectory() as tmp:
        p=pathlib.Path(tmp)
        def identity(name):
            cert=p/(name+'.der');key=p/(name+'.key')
            subprocess.run([str(NATIVE),'--generate-identity','--cert',str(cert),'--key',str(key)],check=True,capture_output=True,timeout=10)
            return cert,key
        hc,hk=identity('host');vc,vk=identity('viewer')
        jpeg=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=30','-frames:v','1','-threads','1','-c:v','mjpeg','-f','image2pipe','pipe:1'],check=True,capture_output=True,timeout=15).stdout
        avc=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=30','-frames:v','1','-c:v','libx264','-preset','ultrafast','-tune','zerolatency','-g','1','-bf','0','-x264-params','aud=1:repeat-headers=1','-f','h264','pipe:1'],check=True,capture_output=True,timeout=15).stdout
        sys.path.insert(0,str(ROOT/'native'))
        from audio import Opus,load_opus,PCM_BYTES,pack,FLAG
        from sync import stamp,pack_audio,pack_video
        enc=Opus(load_opus(),True)
        try:opus=enc.encode(bytes(PCM_BYTES))
        finally:enc.close()
        host=subprocess.Popen([str(NATIVE),'--host','--recover','--relay-safe','--audio','--bind','127.0.0.1:0','--cert',str(hc),'--key',str(hk),'--trust-viewer-cert',str(vc)],stdin=subprocess.PIPE,stderr=subprocess.PIPE)
        timed_host=None
        from relay import generate,LocalAdapter
        import json,socket
        keys=p/'relay';generate(keys)
        relay=None;adapter=None
        stop=threading.Event()
        def send(target=host,timed=False):
            try:
                seq=0
                while not stop.is_set():
                    seq+=1;body=pack(seq,opus)
                    frame=jpeg
                    if timed:
                        at=stamp();body=pack_audio(body,at);frame=pack_video(frame,at)
                    target.stdin.write(struct.pack('>I',FLAG|len(body))+body+struct.pack('>I',len(frame))+frame);target.stdin.flush();time.sleep(.02)
            except (OSError,ValueError):pass
        def instrument(cmd,count,label):
            try:r=subprocess.run(cmd,check=False,capture_output=True,text=True,timeout=120)
            except subprocess.TimeoutExpired:raise RuntimeError(label+' instrumentation timed out') from None
            if r.returncode or ('OK (%d test%s)'%(count,'s' if count!=1 else '')) not in r.stdout or 'FAILURES!!!' in r.stdout:
                # Only report known test identifiers and source line numbers, never raw arguments or exception text.
                failures=re.findall(r'(?:Error in |test=)([A-Za-z][A-Za-z0-9_]{0,80})(?:\(|\s|$)',r.stdout)
                lines=re.findall(r'NativeSessionTest\.java:(\d{1,5})',r.stdout)
                print(label+' failing test identifiers:',','.join(sorted(set(failures))) or 'not reported', 'source lines:',','.join(sorted(set(lines))) or 'not reported',flush=True)
                raise RuntimeError(label+' instrumentation failed')
            print('PASS: '+label,flush=True)
        try:
            addr=host.stderr.readline().decode().strip().split()[1]
            host.stderr.readline();token=host.stderr.readline().decode().strip().split()[2]
            assert re.fullmatch('[a-f0-9]{64}',token)
            relay=subprocess.Popen([sys.executable,str(ROOT/'native'/'relay.py'),'serve','--bind','127.0.0.1:0','--config',str(keys/'relay.json')],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            relay_addr=relay.stdout.readline().decode().strip().split()[-1]
            adapter=LocalAdapter(relay_addr,str(keys/'host.json'),'host',addr);adapter.__enter__()
            relay_secret=json.loads((keys/'viewer.json').read_text())['key']
            worker=threading.Thread(target=send,daemon=True);worker.start()
            def b64(path):return base64.b64encode(path.read_bytes()).decode()
            cmd=['adb','shell','am','instrument','-w','-r','-e','endpoint','10.0.2.2:'+addr.rsplit(':',1)[1],'-e','token',token,'-e','hostCert',b64(hc),'-e','hostKey',b64(hk),'-e','viewerCert',b64(vc),'-e','viewerKey',b64(vk),'-e','avc',base64.b64encode(avc).decode(),'-e','opus',base64.b64encode(opus).decode(),'-e','relayAddress','10.0.2.2:'+relay_addr.rsplit(':',1)[1],'-e','relayKey',relay_secret,RUNNER]
            test='com.somniel.confluence.NativeSessionTest#timestampedDesktopStreamDeliversBothTracks'
            runner=cmd[-1]
            instrument(cmd[:-1]+['-e','class','com.somniel.confluence.NativeSessionTest','-e','notClass',test,runner],6,'Legacy Android integration')
            # Start the timed host only when its test is ready; initial pairing has a 60-second window.
            timed_host=subprocess.Popen([str(NATIVE),'--host','--recover','--audio','--bind','127.0.0.1:0','--cert',str(hc),'--key',str(hk),'--trust-viewer-cert',str(vc)],stdin=subprocess.PIPE,stderr=subprocess.PIPE)
            timed_addr=timed_host.stderr.readline().decode().strip().split()[1]
            timed_host.stderr.readline();timed_token=timed_host.stderr.readline().decode().strip().split()[2]
            assert re.fullmatch('[a-f0-9]{64}',timed_token)
            threading.Thread(target=send,args=(timed_host,True),daemon=True).start()
            instrument(['adb','shell','am','instrument','-w','-r','-e','class',test,'-e','timedEndpoint','10.0.2.2:'+timed_addr.rsplit(':',1)[1],'-e','timedToken',timed_token,'-e','hostCert',b64(hc),'-e','viewerCert',b64(vc),'-e','viewerKey',b64(vk),runner],1,'Timestamped Android integration')
        finally:
            stop.set()
            if adapter:adapter.close()
            if relay and relay.poll() is None:relay.kill();relay.wait(timeout=5)
            if timed_host is not None:
                if timed_host.poll() is None:timed_host.kill();timed_host.wait(timeout=5)
                if timed_host.stdin:timed_host.stdin.close()
                if timed_host.stderr:timed_host.stderr.close()
            if host.poll() is None:host.kill();host.wait(timeout=5)
            if host.stdin:host.stdin.close()
            if host.stderr:host.stderr.close()
if __name__=='__main__':main()
