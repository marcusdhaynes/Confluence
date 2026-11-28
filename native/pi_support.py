"""Raspberry Pi / Linux ARM preview configuration and real local decode check."""
import io
import platform
import shutil
import subprocess
DECODE_LIMITS={'native':(1920,1080),'720p':(1280,720),'540p':(960,540),'360p':(640,360)}

def self_test():
    from viewer import decode_command,ppm_frames
    from decode_pipeline import candidates,choose
    if not shutil.which('ffmpeg'):raise RuntimeError('Install FFmpeg')
    if candidates('auto-safe','h264','Linux','aarch64')!=('v4l2m2m','no'):raise RuntimeError('Invalid ARM decoder order')
    frame=subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=640x360:rate=20','-frames:v','1','-threads','1','-c:v','libx264','-preset','ultrafast','-tune','zerolatency','-g','1','-x264-params','aud=1:repeat-headers=1','-f','h264','pipe:1'],check=True,capture_output=True,timeout=20).stdout
    backend=choose('auto-safe','h264',frame,640,360)
    data=subprocess.run(decode_command('h264',640,360,backend),input=frame,capture_output=True,check=True,timeout=20).stdout
    decoded=list(ppm_frames(io.BytesIO(data),640,360))
    if len(decoded)!=1 or decoded[0][:2]!=(640,360):raise RuntimeError('ARM decoder self-test failed')
    print('PASS: '+platform.machine()+' actual H.264 decode, backend='+backend+'; no physical Pi performance claim')
