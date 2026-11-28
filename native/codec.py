"""Independent H.264 access units for Confluence's lossy datagram transport."""
import io
import re
import subprocess

MAX_FRAME = 2_048_000
HARDWARE = ('h264_nvenc', 'h264_amf', 'h264_qsv', 'h264_videotoolbox')
ENCODER_CHOICES = ('auto', 'mjpeg', 'libx264', *HARDWARE)
START = re.compile(rb'\x00\x00(?:\x00)?\x01')
AUD = re.compile(rb'\x00\x00(?:\x00)?\x01[\x09\x29\x49\x69]')

def validate_h264(unit):
    if not 0 < len(unit) <= MAX_FRAME or not AUD.match(unit):
        raise ValueError('Invalid H.264 access unit or missing delimiter')
    types = {unit[m.end()] & 31 for m in START.finditer(unit) if m.end() < len(unit)}
    if not {7, 8, 5}.issubset(types) or types.intersection({1, 2, 3, 4}):
        raise ValueError('H.264 frame is not independently decodable (requires SPS, PPS and IDR)')
    return unit

def h264_units(stream):
    """Split a bounded Annex B stream at access-unit delimiters, including split reads."""
    buffer = bytearray()
    search = 0
    while True:
        chunk = stream.read(4096)
        if not chunk:
            if buffer:
                yield validate_h264(bytes(buffer))
            return
        buffer.extend(chunk)
        if len(buffer) >= 5 and not AUD.match(buffer):
            raise ValueError('H.264 stream must begin with an access-unit delimiter')
        while True:
            marker = AUD.search(buffer, max(5, search))
            if marker is None:
                if len(buffer) > MAX_FRAME + 5:
                    raise ValueError('H.264 access unit exceeds transport limit')
                search = max(5, len(buffer) - 4)
                break
            yield validate_h264(bytes(buffer[:marker.start()]))
            del buffer[:marker.start()]
            search = 5

def codec_format(frame):
    if frame.startswith(b'\xff\xd8') and frame.endswith(b'\xff\xd9'):
        return 'mjpeg'
    validate_h264(frame)
    return 'h264'

def encoder_command(base, encoder, kbps):
    if encoder == 'mjpeg':
        return list(base)
    if encoder not in ('libx264', *HARDWARE):
        raise ValueError('Unsupported encoder')
    if not 250 <= kbps <= 100_000:
        raise ValueError('Bitrate must be 250–100000 kbps')
    prefix = list(base[:base.index('-c:v')])
    common = ['-c:v', encoder, '-g', '1', '-bf', '0', '-pix_fmt', 'yuv420p',
              '-b:v', f'{kbps}k', '-maxrate', f'{kbps}k', '-bufsize', f'{max(125, kbps//2)}k']
    options = {
        'libx264': ['-preset','ultrafast','-tune','zerolatency','-threads','2',
                    '-x264-params','aud=1:repeat-headers=1:scenecut=0'],
        'h264_nvenc': ['-preset','p1','-tune','ull','-zerolatency','1'],
        'h264_amf': ['-usage','ultralowlatency'],
        'h264_qsv': ['-async_depth','1'],
        'h264_videotoolbox': ['-realtime','1','-allow_sw','0'],
    }[encoder]
    delimiter = [] if encoder == 'libx264' else ['-bsf:v','h264_metadata=aud=insert']
    return prefix + common + options + delimiter + ['-flush_packets','1','-f','h264','pipe:1']

def smoke_encoder(base, encoder, kbps):
    """A driver must emit three independently decodable frames, not just list a codec."""
    cmd = encoder_command(base, encoder, kbps)
    cmd[-3:-3] = ['-frames:v', '3']
    try:
        result = subprocess.run(cmd, capture_output=True, check=True, timeout=8)
        frames = list(h264_units(io.BytesIO(result.stdout)))
        if len(frames) != 3:
            return False
        decoded = subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-f','h264',
                                  '-i','pipe:0','-frames:v','3','-f','null','-'],
                                 input=result.stdout, capture_output=True, timeout=8)
        return decoded.returncode == 0
    except (ValueError, OSError, subprocess.SubprocessError):
        return False

def choose_encoder(request, synthetic_base, kbps, probe=smoke_encoder):
    if request == 'mjpeg':
        return request
    candidates = (*HARDWARE, 'libx264') if request == 'auto' else (request,)
    for encoder in candidates:
        if probe(synthetic_base, encoder, kbps):
            return encoder
    if request == 'auto':
        return 'mjpeg'
    raise RuntimeError(f'{request} failed independent-frame encode/decode probe; choose auto or mjpeg')
