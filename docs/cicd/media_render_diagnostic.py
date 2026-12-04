"""Read-only diagnostic for the original headless renderer acceptance failure.
Does not replace the acceptance test or turn its failure into a success.
"""
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'native'))
from codec import encoder_command
from media import capture_args
from render import command


def main():
    for encoder, fmt in [('libx264', 'h264'), ('mjpeg', 'mjpeg')]:
        encode = encoder_command(capture_args('synthetic', 30, 320), encoder, 1500)
        encode[-3:-3] = ['-frames:v', '4']
        raw = subprocess.run(encode, check=True, capture_output=True, timeout=15).stdout
        with tempfile.TemporaryDirectory() as folder:
            cmd = command('software', fmt, 30, headless=True)
            cmd = [x for x in cmd if x not in ('--vo=null', '--framedrop=vo')]
            cmd[-2:-2] = ['--vo=image', '--vo-image-format=png', '--vo-image-outdir='+folder,
                          '--untimed', '--framedrop=no', '--frames=4']
            # Diagnostic run only: enable terminal output suppressed by the app.
            cmd = ['--terminal=yes' if x == '--no-terminal' else x for x in cmd]
            cmd[-2:-2] = ['--msg-level=all=v']
            print('DIAGNOSTIC', fmt, shlex.join(cmd), flush=True)
            result = subprocess.run(cmd, input=raw, capture_output=True, timeout=20)
            print('exit', result.returncode, 'frames', len(list(Path(folder).glob('*.png'))), flush=True)
            for stream in (result.stdout, result.stderr):
                print(stream.decode(errors='replace')[-16000:], flush=True)


if __name__ == '__main__':
    main()
