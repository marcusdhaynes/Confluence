"""Explicit-consent FFmpeg capture and native QUIC media diagnostic."""
import argparse
import json
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import getpass
import threading
import queue
import time
from codec import MAX_FRAME, ENCODER_CHOICES, choose_encoder, encoder_command, h264_units, codec_format
from pacing import FramePacer, parse_report
from quality import Profile, QualityController, ladder
ENCODERS = ('h264_nvenc', 'hevc_nvenc', 'av1_nvenc', 'h264_amf', 'hevc_amf', 'av1_amf', 'h264_qsv', 'hevc_qsv', 'av1_qsv', 'h264_videotoolbox', 'hevc_videotoolbox')

def capture_args(source, fps, width, display=None, device=None, system=None):
    if not 1 <= fps <= 60 or not 160 <= width <= 1920 or width % 2:
        raise ValueError('FPS must be 1–60 and width even, 160–1920')
    system = system or platform.system()
    if source == 'synthetic':
        input_args = ['-f', 'lavfi', '-i', f'testsrc2=size=640x360:rate={fps}']
    elif source == 'screen' and system == 'Windows':
        input_args = ['-f', 'gdigrab', '-framerate', str(fps), '-i', 'desktop']
    elif source == 'screen' and system == 'Linux':
        display = display or os.environ.get('DISPLAY')
        if not display or os.environ.get('XDG_SESSION_TYPE') == 'wayland':
            raise ValueError('Screen capture requires X11; Wayland portal not implemented')
        input_args = ['-f', 'x11grab', '-framerate', str(fps), '-i', display]
    elif source == 'screen' and system == 'Darwin':
        if not device or not re.fullmatch(r'\d{1,3}', device):
            raise ValueError('Specify the AVFoundation screen device index using --device')
        input_args = ['-f', 'avfoundation', '-framerate', str(fps), '-i', device + ':none']
    else:
        raise ValueError('Unsupported capture source or platform')
    return ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', *input_args, '-an', '-vf', f'scale={width}:-2', '-r', str(fps), '-c:v', 'mjpeg', '-threads', '1', '-q:v', '6', '-f', 'image2pipe', 'pipe:1']

def frames(stream):
    """Bounded scanner for FFmpeg-generated JPEG output (no arbitrary JPEG input)."""
    buf = bytearray()
    while True:
        chunk = stream.read(4096)
        if not chunk:
            if buf:
                raise ValueError('Truncated JPEG stream')
            return
        buf.extend(chunk)
        while buf:
            start = buf.find(b'\xff\xd8')
            if start != 0:
                if start == -1 and buf == b'\xff':
                    break
                raise ValueError('Unexpected image pipe bytes')
            end = buf.find(b'\xff\xd9', 2)
            if end == -1:
                if len(buf) > MAX_FRAME:
                    raise ValueError('Frame exceeds transport limit; reduce width')
                break
            end += 2
            if end > MAX_FRAME:
                raise ValueError('Frame exceeds transport limit; reduce width')
            yield bytes(buf[:end])
            del buf[:end]

def read_exact(stream, size):
    data = bytearray()
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            raise EOFError('Native media diagnostic ended prematurely')
        data.extend(chunk)
    return bytes(data)

def transfer(frame, proc):
    proc.stdin.write(struct.pack('>I', len(frame)) + frame)
    proc.stdin.flush()
    size, = struct.unpack('>I', read_exact(proc.stdout, 4))
    if not 0 < size <= MAX_FRAME:
        raise ValueError('Invalid native response size')
    recovered = read_exact(proc.stdout, size)
    if recovered != frame:
        raise ValueError('Native frame recovery mismatch')
    return recovered

def probe_encoders():
    listed = subprocess.run(['ffmpeg', '-hide_banner', '-encoders'], capture_output=True, text=True, check=True, timeout=15).stdout
    results = {}
    for name in ENCODERS:
        if not re.search(r'(?m)^\s*V\S*\s+' + re.escape(name) + r'\s', listed):
            results[name] = 'not listed'
            continue
        try:
            run = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=128x128:rate=30', '-frames:v', '1', '-c:v', name, '-f', 'null', '-'], capture_output=True, timeout=12)
            results[name] = 'smoke passed' if run.returncode == 0 else 'listed but unusable'
        except subprocess.TimeoutExpired:
            results[name] = 'timed out'
    return results

def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def write_frame(pipe, frame):
    if not 0 < len(frame) <= MAX_FRAME:
        raise ValueError('Invalid frame length')
    pipe.write(struct.pack('>I', len(frame)))
    pipe.write(frame)
    pipe.flush()

def stop_requested(args):
    return bool(getattr(args,'stop_file',None) and os.path.isfile(args.stop_file))

def watch_view_stop(args,native):
    if not getattr(args,'stop_file',None):return
    def watch():
        while native.poll() is None:
            if stop_requested(args):
                stop(native);return
            time.sleep(.1)
    threading.Thread(target=watch,daemon=True).start()

def serve(args):
    if not args.native or not args.cert or not args.key or not args.bind:
        raise ValueError('--serve requires --native, --cert, --key and explicit --bind IP:PORT')
    capture_args(args.source, args.fps, args.width, device=args.device)
    probe_base = capture_args('synthetic', args.fps, args.width)
    encoder = choose_encoder(args.encoder, probe_base, args.bitrate)
    print(f'Encoder selected: {encoder}', file=sys.stderr, flush=True)
    if stop_requested(args):return 0
    if args.adaptive_quality and args.fixed_rate:
        raise ValueError('--adaptive-quality and --fixed-rate cannot be combined')
    if args.adaptive_quality and encoder == 'mjpeg':
        raise ValueError('Adaptive quality currently requires an H.264 encoder')
    quality = QualityController(ladder(args.width, args.bitrate, args.fps)) if args.adaptive_quality else None
    profile = Profile(args.width, args.bitrate, args.fps)
    def command_for(p):
        capture_base = capture_args(args.source, p.fps, p.width, device=args.device)
        if args.source == 'synthetic':
            capture_base.insert(capture_base.index('-i'), '-re')
        return encoder_command(capture_base, encoder, p.kbps)
    native_cmd = [args.native,'--host','--bind',args.bind,'--cert',args.cert,'--key',args.key,'--frame-budget-ms',str(args.frame_budget_ms)]
    if args.trust_viewer_cert:native_cmd.extend(['--trust-viewer-cert',args.trust_viewer_cert])
    if getattr(args,'relay_server',None):native_cmd.append('--relay-safe')
    if args.recover:
        native_cmd.append('--recover')
    if args.audio:
        if not args.recover or not args.allow_audio_capture:
            raise ValueError('Audio requires --recover and explicit --allow-audio-capture')
        from audio import load_opus,audio_command
        audio_lib=load_opus(args.opus_library)
        audio_cmd=audio_command(args.audio_source,args.audio_device)
        native_cmd.append('--audio')
    if args.allow_input:
        if platform.system()!='Windows' or args.source!='screen' or not args.allow_screen_capture:
            raise ValueError('Remote input requires a Windows screen host and explicit capture consent')
        print('WARNING: the paired viewer may control your desktop. Stop the host to revoke.',file=sys.stderr,flush=True)
        native_cmd.append('--allow-input')
    if args.gamepad_dll:
        if not args.allow_input:raise ValueError('--gamepad-dll requires explicit --allow-input')
        native_cmd.extend(['--gamepad-dll',os.path.abspath(args.gamepad_dll)])
    pacer = FramePacer(args.fps, enabled=not args.fixed_rate)
    host = subprocess.Popen(native_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    def read_diagnostics():
        for raw in host.stderr:
            line = raw.decode(errors='replace').rstrip('\r\n')
            print(line, file=sys.stderr, flush=True)
            report = parse_report(line)
            if report is not None:
                if quality is not None:
                    quality.observe(report)
                changed = pacer.observe(report)
                if changed is not None:
                    print(f'Adaptive send target: {changed:.1f} FPS (local queue pressure)', file=sys.stderr, flush=True)
    diagnostics = threading.Thread(target=read_diagnostics, daemon=True)
    diagnostics.start()
    capture = None
    worker = None
    audio_capture=None
    audio_pending=queue.Queue(maxsize=3)
    def send_audio(body):
        if args.av_sync:
            from sync import pack_audio,stamp
            body=pack_audio(body,stamp())
        # Capture never blocks on the video/native pipe.
        try:audio_pending.put_nowait(body)
        except queue.Full:
            try:audio_pending.get_nowait()
            except queue.Empty:pass
            audio_pending.put_nowait(body)
    def drain_audio():
        for _ in range(3):
            try:body=audio_pending.get_nowait()
            except queue.Empty:return
            host.stdin.write(struct.pack('>I',0x80000000|len(body))+body);host.stdin.flush()
    def start_capture(p):
        process = subprocess.Popen(command_for(p), stdout=subprocess.PIPE, bufsize=0)
        pending = queue.Queue(maxsize=1)
        finished = threading.Event()
        failure = []
        def read_capture():
            try:
                iterator = frames(process.stdout) if encoder == 'mjpeg' else h264_units(process.stdout)
                for frame in iterator:
                    if args.av_sync:
                        from sync import pack_video,stamp
                        frame=pack_video(frame,stamp())
                    try:
                        pending.put_nowait(frame)
                    except queue.Full:
                        try: pending.get_nowait()
                        except queue.Empty: pass
                        pending.put_nowait(frame)
                if process.wait() != 0:
                    failure.append(RuntimeError('FFmpeg capture failed'))
            except Exception as error:
                failure.append(error)
            finally:
                finished.set()
        thread = threading.Thread(target=read_capture, daemon=True)
        thread.start()
        return process, thread, pending, finished, failure
    def close_capture(process, thread):
        stop(process)
        thread.join(timeout=3)
        if thread.is_alive():
            raise RuntimeError('Capture worker did not stop')
        process.stdout.close()
    try:
        capture, worker, latest, finished, failure = start_capture(profile)
        if args.audio:
            from audio import Capture
            audio_capture=Capture(audio_lib,audio_cmd,args.audio_bitrate*1000,send_audio)
        while host.poll() is None and not stop_requested(args):
            if audio_capture is not None and audio_capture.error:raise audio_capture.error
            desired = quality.current() if quality is not None else profile
            if desired != profile:
                # Preserve the authenticated QUIC connection and control stream.
                # Stop the previous encoder and discard its queue before switching.
                close_capture(capture, worker)
                capture = worker = None
                profile = desired
                print(f'Adaptive quality: width={profile.width} bitrate={profile.kbps} fps={profile.fps}',
                      file=sys.stderr, flush=True)
                capture, worker, latest, finished, failure = start_capture(profile)
            drain_audio()
            try:
                frame = latest.get(timeout=.02 if args.audio else .2)
            except queue.Empty:
                if finished.is_set(): break
                continue
            if pacer.admit():
                write_frame(host.stdin, frame)
        if failure and not stop_requested(args):
            raise failure[0]
        if audio_capture is not None:audio_capture.close();audio_capture=None
        if host.poll() is None:
            host.stdin.close()
            return host.wait(timeout=10)
        return host.returncode
    except BrokenPipeError:
        return host.wait(timeout=5)
    finally:
        if capture is not None: stop(capture)
        if host.poll() is None: stop(host)
        if audio_capture is not None:audio_capture.close()
        if host.stdin and not host.stdin.closed: host.stdin.close()
        if worker is not None: worker.join(timeout=2)
        if capture is not None and worker is not None and not worker.is_alive(): capture.stdout.close()
        diagnostics.join(timeout=2)
        if host.stderr: host.stderr.close()

def view(args):
    from pi_support import DECODE_LIMITS
    decode_limit=getattr(args,'decode_limit','native')
    if decode_limit not in DECODE_LIMITS:raise ValueError('Invalid decode limit')
    if decode_limit!='native' and (not args.control or args.renderer=='legacy'):raise ValueError('Decode limits require SDL control viewer')
    if args.av_sync and (not args.control or args.renderer=='legacy' or not args.audio or not args.recover):raise ValueError('Timestamped A/V requires SDL control, audio and recovery')
    if args.av_sync:
        import av
    if not args.native or not args.trust_cert or not args.address:
        raise ValueError('--view requires --native, --trust-cert and --address')
    if not args.control:
        from render import choose
        renderer=choose(args.renderer)
        if args.audio and not shutil.which('ffplay'):raise ValueError('ffplay is required for audio output')
    elif args.renderer=='legacy' and args.fullscreen:
        raise ValueError('Fullscreen requires SDL control display')
    env = os.environ.copy()
    env['CONFLUENCE_TOKEN'] = args.token or env.get('CONFLUENCE_TOKEN') or getpass.getpass('Host pairing token: ')
    cmd=[args.native,'--view','--address',args.address,'--trust-cert',args.trust_cert]
    if bool(args.viewer_cert)!=bool(args.viewer_key):raise ValueError('Viewer certificate and key must be supplied together')
    if args.viewer_cert:cmd.extend(['--viewer-cert',args.viewer_cert,'--viewer-key',args.viewer_key])
    if getattr(args,'relay_server',None):
        cmd.append('--relay-safe')
        if args.relay_mode=='auto':cmd.extend(['--relay-address',args.relay_local])
    if args.recover:
        cmd.append('--recover')
    if args.audio:
        if not args.recover:raise ValueError('Audio requires --recover')
        if not shutil.which('ffplay'):raise ValueError('ffplay is required for audio output')
        from audio import load_opus
        audio_lib=load_opus(args.opus_library)
        cmd.append('--audio')
    if args.gamepad is not None and (not args.control or platform.system() not in ('Windows','Linux')):
        raise ValueError('--gamepad requires Windows/Linux viewer with --control')
    if args.gamepad is not None and platform.system()=='Linux' and args.renderer=='legacy':raise ValueError('Linux gamepad requires SDL renderer')
    if getattr(args,'handheld_controls',False) and (platform.system()!='Linux' or args.gamepad is None or not args.control or args.renderer=='legacy'):raise ValueError('Handheld controls require Linux SDL gamepad mode')
    if args.extended_input and not args.control:
        raise ValueError('--extended-input requires --control')
    if args.control:
        from control import run_panel
        from gpu_control import run as run_gpu,DisplayUnavailable
        def attempt():
            if stop_requested(args):return ('closed',False) if args.recover else 0
            native=subprocess.Popen(cmd+['--control']+(['--extended-input'] if args.extended_input else [])+(['--gamepad'] if args.gamepad is not None else []),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,bufsize=0)
            watch_view_stop(args,native)
            audio_player=None;timeline=None
            try:
                if args.audio:
                    from audio import Playback
                    if args.av_sync:
                        from sync import Timeline
                        from timed_view import TimedPlayback
                        timeline=Timeline();audio_player=TimedPlayback(audio_lib,args.audio_volume,timeline)
                    else:audio_player=Playback(audio_lib,args.audio_volume,gate_video=True)
                if args.renderer!='legacy':
                    try:return run_gpu(native,args.recover,args.extended_input or args.gamepad is not None,args.gamepad,accelerated=args.renderer!='software',fullscreen=args.fullscreen,hwdec='no' if args.renderer=='software' else args.hwdec,audio_player=audio_player,timeline=timeline,handheld=getattr(args,'handheld_controls',False),max_size=DECODE_LIMITS[decode_limit])
                    except DisplayUnavailable:
                        if args.av_sync or decode_limit!='native' or getattr(args,'handheld_controls',False) or (args.gamepad is not None and platform.system()=='Linux'):raise
                        print('SDL display unavailable; falling back to focused Tk control panel',file=sys.stderr,flush=True)
                return run_panel(native, recover=args.recover, extended=args.extended_input or args.gamepad is not None, controller_index=args.gamepad,audio_player=audio_player)
            finally:
                stop(native)
                if audio_player:audio_player.close()
                for pipe in (native.stdin,native.stdout,native.stderr):
                    if pipe:pipe.close()
        if args.recover:
            return recover_control(attempt)
        return attempt()
    if stop_requested(args):return 0
    native=subprocess.Popen(cmd,stdout=subprocess.PIPE,env=env,bufsize=0)
    watch_view_stop(args,native)
    return play_stream(native, audio_lib if args.audio else None, args.audio_volume, renderer,args.fps,args.hwdec,args.fullscreen)

def recover_control(attempt, clock=time.monotonic, sleep=time.sleep):
    """Each attempt owns a new process, decoder, window and input queue."""
    deadline = clock() + 30
    delay = .25
    while True:
        result, displayed = attempt()
        if result == 'closed':return 0
        if result != 'retry':return 1
        if displayed:
            deadline = clock() + 30
            delay = .25
        remaining = deadline - clock()
        if remaining <= 0:return 1
        print('Control connection interrupted; retrying with input disarmed',file=sys.stderr,flush=True)
        sleep(min(delay,remaining))
        if clock() >= deadline:return 1
        delay = min(2,delay*2)


def play_stream(native, audio_lib=None, volume=100, renderer='legacy',fps=60,hwdec='auto-safe',fullscreen=False):
    from render import Renderer
    player = None
    audio_player=None
    fmt = None
    try:
        while True:
            first = native.stdout.read(1)
            if not first: break
            size, = struct.unpack('>I', first + read_exact(native.stdout, 3))
            if size & 0x80000000:
                size &= 0x7fffffff
                if audio_lib is None or not 8<size<=1000:raise ValueError('Invalid native audio size')
                if audio_player is None:
                    from audio import Playback
                    audio_player=Playback(audio_lib,volume)
                if audio_player.error:raise audio_player.error
                audio_player.push(read_exact(native.stdout,size));continue
            if not 0 < size <= MAX_FRAME: raise ValueError('Invalid native frame size')
            frame = read_exact(native.stdout, size)
            current = codec_format(frame)
            if fmt is None:
                fmt = current
                player = Renderer(renderer,fmt,fps,hwdec,fullscreen)
            elif current != fmt:
                raise ValueError('Unexpected codec change; start a new session')
            if not player.push(frame):return 0
        return native.wait(timeout=10)
    except BrokenPipeError:
        return 0 if player is not None and player.closed and not player.error else 1
    finally:
        stop(native)
        if audio_player is not None:audio_player.close()
        if player is not None:player.close()

def routed_session(args,mode):
    """Run an integrated local relay adapter, with explicit operator-provided credentials."""
    service=getattr(args,'relay_service',None)
    ticket=os.environ.pop('CONFLUENCE_RELAY_TICKET',None) if service else None
    lifetime=7200
    if service:
        if args.relay_server or args.relay_config or not args.recover or not ticket:raise ValueError('Service mode requires a fresh role ticket and recovery; no manual relay config')
        if mode=='host' and (not args.trust_viewer_cert or args.allow_input):raise ValueError('Allocated relay host requires approved viewer and no input')
        if mode=='viewer' and (args.control or not args.viewer_cert or not args.viewer_key or args.relay_mode not in ('auto','relay-only')):raise ValueError('Allocated relay viewer requires mutual TLS and view-only mode')
        from relay_client import redeem
        args.relay_server,args.relay_config,lifetime=redeem(service,ticket,mode if mode=='host' else 'viewer')
    if not args.relay_server and not args.relay_config:
        if args.relay_mode!='direct':raise ValueError('Provide relay server and role-specific config')
        return serve(args) if mode=='host' else view(args)
    if not args.relay_server or not args.relay_config or not args.recover:
        raise ValueError('Relay requires server, role-specific config and recovery on both devices')
    from relay import LocalAdapter
    if mode=='host':
        if not args.trust_viewer_cert or not args.bind:raise ValueError('Relay host requires an approved viewer certificate')
        ip,_,port=args.bind.rpartition(':')
        if ip not in ('0.0.0.0','127.0.0.1') or not port.isdecimal() or not 1<=int(port)<=65535:raise ValueError('Relay host must bind loopback or wildcard and a fixed port')
        target='127.0.0.1:'+port
    else:
        if args.relay_mode not in ('auto','relay-only') or args.control or not args.viewer_cert or not args.viewer_key:raise ValueError('Relay viewer requires view-only recovery and its own identity')
        target=None
    with LocalAdapter(args.relay_server,args.relay_config,mode if mode=='host' else 'viewer',target,enable_punch=mode=='host' or args.relay_mode=='auto',lifetime=lifetime) as adapter:
        print('Relay adapter ready (operator-configured)',file=sys.stderr,flush=True)
        if mode=='viewer':
            args.relay_local=adapter.local_address
            if args.relay_mode=='relay-only':args.address=args.relay_local
        return serve(args) if mode=='host' else view(args)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    from render import RENDERERS,HWDEC
    parser.add_argument('--renderer',choices=RENDERERS,default='auto',help='View-only output: mpv GPU, mpv software decoding, or legacy ffplay')
    parser.add_argument('--hwdec',choices=HWDEC,default='auto-safe',help='Requested hardware decoder; runtime probe and software fallback in SDL control mode')
    from pi_support import DECODE_LIMITS
    parser.add_argument('--decode-limit',choices=DECODE_LIMITS,default='native',help='Limit SDL control viewer decoded RGB dimensions; does not change the remote host encoder')
    parser.add_argument('--fullscreen',action='store_true',help='Start the view-only player fullscreen')
    parser.add_argument('--stop-file',help='Private launcher stop-request file; no remote control of this path')
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--serve', action='store_true', help='Host a direct encrypted QUIC screen stream')
    parser.add_argument('--view', action='store_true', help='View a direct encrypted QUIC stream')
    parser.add_argument('--bind', help='Host UDP bind address, e.g. 0.0.0.0:45455')
    parser.add_argument('--address', help='Host IP:port for viewer')
    parser.add_argument('--cert', help='Host certificate DER')
    parser.add_argument('--key', help='Host private key DER')
    parser.add_argument('--trust-cert', help='Trusted host certificate DER on viewer')
    parser.add_argument('--trust-viewer-cert',help='Require this exact viewer public DER certificate and its private-key proof')
    parser.add_argument('--viewer-cert',help='Viewer public DER certificate')
    parser.add_argument('--viewer-key',help='Viewer private DER key; never share')
    parser.add_argument('--token', help='Host pairing token; keep it private')
    parser.add_argument('--source', choices=['synthetic', 'screen'], default='synthetic')
    parser.add_argument('--allow-screen-capture', action='store_true')
    parser.add_argument('--allow-input', action='store_true', help='Explicitly allow the paired viewer to control this Windows screen host')
    parser.add_argument('--relay-service',help='Trusted HTTPS allocation origin; ticket supplied via CONFLUENCE_RELAY_TICKET environment')
    parser.add_argument('--relay-server',help='Authorized self-hosted IPv4 relay host:port')
    parser.add_argument('--relay-config',help='Private role-specific relay config; never share')
    parser.add_argument('--relay-mode',choices=['direct','auto','relay-only'],default='direct')
    parser.add_argument('--recover', action='store_true', help='Opt-in recovery with a 30-second reconnect window; enable on both endpoints')
    parser.add_argument('--av-sync',action='store_true',help='Experimental shared timestamp timeline; enable on both host and SDL control viewer')
    parser.add_argument('--audio', action='store_true', help='Opt-in Opus audio on recoverable view/control sessions')
    parser.add_argument('--allow-audio-capture', action='store_true')
    parser.add_argument('--audio-source', choices=['synthetic','system'], default='synthetic')
    parser.add_argument('--audio-device', help='Explicit system monitor/loopback capture device')
    parser.add_argument('--opus-library', help='Absolute trusted local libopus path')
    parser.add_argument('--audio-bitrate', type=int, choices=range(24,129), default=64)
    parser.add_argument('--audio-volume', type=int, choices=range(101), default=100)
    parser.add_argument('--gamepad-dll', help='Trusted local virtual Xbox controller client DLL; requires host input consent')
    parser.add_argument('--gamepad', type=int, choices=range(4), help='Controller slot (0–3): Windows XInput or Linux SDL')
    parser.add_argument('--handheld-controls',action='store_true',help='Linux SDL: reserve Back to arm/release, Start+Back to disconnect')
    parser.add_argument('--extended-input', action='store_true', help='Negotiate relative mouse and wheel input on an updated host')
    parser.add_argument('--control', action='store_true', help='Open a focused input panel; the host must authorize input')
    parser.add_argument('--device')
    parser.add_argument('--encoder', choices=ENCODER_CHOICES, default='auto', help='Live host codec; auto tests GPU encoders then falls back')
    parser.add_argument('--bitrate', type=int, default=3000, help='H.264 bitrate target in kbps')
    parser.add_argument('--frame-budget-ms', type=int, choices=range(10,251), default=100, metavar='10–250', help='Maximum per-frame send queue admission time in ms')
    parser.add_argument('--adaptive-quality', action='store_true', help='Experimental H.264 resolution, bitrate and capture-rate switching')
    parser.add_argument('--fixed-rate', action='store_true', help='Disable adaptive native send pacing (diagnostics and queue bounds remain active)')
    parser.add_argument('--fps', type=int, default=30)
    parser.add_argument('--width', type=int, default=640)
    parser.add_argument('--count', type=int, default=30)
    parser.add_argument('--native', help='Path to the built confluence-native-probe executable')
    parser.add_argument('--output', help='New local MJPEG file; never overwritten')
    args = parser.parse_args()
    if not shutil.which('ffmpeg'):
        parser.error('FFmpeg is required on PATH')
    if args.probe:
        print(json.dumps(probe_encoders(), indent=2))
        return
    if args.serve and args.view:
        parser.error('Choose only one of --serve or --view')
    if args.av_sync and (not args.audio or not args.recover or not (args.serve or args.view)):
        parser.error('Timestamped A/V requires audio and recoverable streaming')
    if args.serve:
        if args.source == 'screen' and not args.allow_screen_capture:
            parser.error('Screen capture requires explicit --allow-screen-capture')
        raise SystemExit(routed_session(args,'host'))
    if args.view:
        raise SystemExit(routed_session(args,'viewer'))
    if not args.native or not args.output or not 1 <= args.count <= 300:
        parser.error('--native, --output and a frame count of 1–300 are required')
    if args.source == 'screen' and not args.allow_screen_capture:
        parser.error('Screen capture requires explicit --allow-screen-capture')
    cmd = capture_args(args.source, args.fps, args.width, device=args.device)
    with open(args.output, 'xb') as output:
        native = subprocess.Popen([args.native, '--media'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        capture = None
        try:
            capture = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=0)
            for i, frame in enumerate(frames(capture.stdout), 1):
                output.write(transfer(frame, native))
                if i == args.count:
                    break
            else:
                raise RuntimeError('Capture ended before requested frame count')
            native.stdin.close()
            if native.wait(timeout=15):
                raise RuntimeError('Native diagnostic failed')
            print(f'PASS: {args.count} captured frames recovered byte-for-byte over local QUIC')
        finally:
            if capture is not None:
                stop(capture)
            stop(native)

if __name__ == '__main__':
    main()
