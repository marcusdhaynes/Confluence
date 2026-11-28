"""Exercise the actual archive via the updater's extraction path before publication."""
import argparse
import pathlib
import platform
import subprocess
import sys
import tempfile
import zipfile

ROOT=pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'native'))
from update import extract,executable,read_build,platform_tag

def run(*args,**kwargs):
    subprocess.run([str(a) for a in args],check=True,**kwargs)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--expected-arch',choices=['x64','arm64'],required=True)
    a=p.parse_args()
    system=platform.system()
    tag,extension=platform_tag()
    if not tag.endswith('-'+a.expected_arch):raise RuntimeError('Unexpected package target')
    prefix='Confluence-0.1.0-alpha-'+tag
    out=ROOT/'release-out';archive=out/(prefix+'-portable'+extension)
    installer=out/(prefix+{'Windows':'-setup.exe','Linux':'.deb','Darwin':'.dmg'}[system])
    for item in (archive,installer):
        if not item.is_file() or item.stat().st_size<=0:raise RuntimeError('Missing package '+item.name)
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    with tempfile.TemporaryDirectory(prefix='confluence-extracted-check-') as td:
        temp=pathlib.Path(td)
        app=extract(archive,temp,system)
        exe=executable(app,system)
        if read_build(exe.parent)['commit']!=commit:raise RuntimeError('Package contains wrong build identity')
        if system=='Darwin':run('codesign','--verify','--deep','--strict',app,timeout=90)
        run(exe,'--self-test',cwd=exe.parent,timeout=100)
        if system=='Linux':
            deb=temp/'deb';deb.mkdir()
            run('dpkg-deb','--extract',installer,deb,timeout=120)
            installed=deb/'opt'/'confluence'/'Confluence'
            if read_build(installed.parent)['commit']!=commit:raise RuntimeError('DEB contains wrong build identity')
            run(installed,'--self-test',cwd=installed.parent,timeout=100)
        elif system=='Darwin':
            run('hdiutil','verify',installer,timeout=180)
    print('PASS: '+tag+' archive extraction, build identity, packaged runtime and available installer checks')
if __name__=='__main__':main()
