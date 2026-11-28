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
import time

MAX_FRAME = 256_000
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


def serve(args):
    if not args.native or not args.cert or not args.key or not args.bind:
        raise ValueError('--serve requires --native, --cert, --key and explicit --bind IP:PORT')
    native_cmd=[args.native,'--host','--bind',args.bind,'--cert',args.cert,'--key',args.key]
    capture=subprocess.Popen(capture_args(args.source,args.fps,args.width,device=args.device),stdout=subprocess.PIPE,bufsize=0)
    try:
        host=subprocess.Popen(native_cmd,stdin=capture.stdout)
        capture.stdout.close()
        return host.wait()
    finally:
        stop(capture)

def view(args):
    if not args.native or not args.trust_cert or not args.token or not args.address:
        raise ValueError('--view requires --native, --trust-cert, --token and --address')
    if not shutil.which('ffplay'):
        raise ValueError('ffplay is required for the live viewer')
    env=os.environ.copy()
    env['CONFLUENCE_TOKEN']=args.token
    native=subprocess.Popen([args.native,'--view','--address',args.address,'--trust-cert',args.trust_cert],stdout=subprocess.PIPE,stderr=None,env=env,bufsize=0)
    player=subprocess.Popen(['ffplay','-hide_banner','-loglevel','warning','-fflags','nobuffer','-flags','low_delay','-f','mjpeg','-i','pipe:0','-an','-framedrop','-window_title','Confluence'],stdin=subprocess.PIPE)
    try:
        while True:
            prefix=native.stdout.read(4)
            if not prefix: break
            if len(prefix)!=4: raise EOFError('Truncated native frame header')
            size,=struct.unpack('>I',prefix)
            if not 0<size<=MAX_FRAME: raise ValueError('Invalid frame size from native client')
            player.stdin.write(read_exact(native.stdout,size))
            player.stdin.flush()
        return native.wait()
    finally:
        if player.stdin and not player.stdin.closed: player.stdin.close()
        stop(native)
        stop(player)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--serve', action='store_true', help='Host a direct encrypted QUIC screen stream')
    parser.add_argument('--view', action='store_true', help='View a direct encrypted QUIC stream')
    parser.add_argument('--bind', help='Host UDP bind address, e.g. 0.0.0.0:45455')
    parser.add_argument('--address', help='Host IP:port for viewer')
    parser.add_argument('--cert', help='Host certificate PEM')
    parser.add_argument('--key', help='Host private key PEM')
    parser.add_argument('--trust-cert', help='Trusted host certificate PEM on viewer')
    parser.add_argument('--token', help='Host pairing token; keep it private')
    parser.add_argument('--source', choices=['synthetic', 'screen'], default='synthetic')
    parser.add_argument('--allow-screen-capture', action='store_true')
    parser.add_argument('--device')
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
    if args.serve:
        if args.source == 'screen' and not args.allow_screen_capture:
            parser.error('Screen capture requires explicit --allow-screen-capture')
        raise SystemExit(serve(args))
    if args.view:
        raise SystemExit(view(args))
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
