"""Test the actual desktop and APK transfer gates on deliberately damaged fixtures."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import zipfile

from package_provenance import PREFIX, TARGETS, inventory
from verify_extension import self_test as extension_self_test
ROOT = Path(__file__).resolve().parents[2]
SHA='a'*40
RUN='123'


def source(file, anchor):
    tail=(ROOT/'.github/workflows'/file).read_text().split(anchor,1)[1]
    return textwrap.dedent(tail.split("          python3 - <<'PY'\n",1)[1].split("\n          PY",1)[0])


def execute(code, root, expected, label):
    env=dict(os.environ,GITHUB_SHA=SHA,GITHUB_RUN_ID=RUN)
    result=subprocess.run([sys.executable,'-c',code],cwd=root,env=env,capture_output=True,text=True,timeout=10)
    assert (result.returncode==0)==expected,(label,result.stdout,result.stderr)
    print('PASS transfer guard',label,'accepted' if expected else 'rejected')


def desktop():
    code=source('desktop-packages.yml','- name: Verify transferred package bytes against build provenance')
    for scenario in ('valid','missing','corrupt','extra','wrong-sha','wrong-run','duplicate','traversal'):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            packages=root/'packages'; packages.mkdir()
            proofs=root/'provenance'; proofs.mkdir()
            for target in ('windows-x64','linux-x64','macos-x64','macos-arm64'):
                work=root/target;work.mkdir()
                for suffix in TARGETS[target]:
                    (work/(PREFIX+target+suffix)).write_bytes(b'synthetic fixture')
                proof={'target':target,'source_sha':SHA,'run_id':RUN,'packages':inventory(work,target)}
                for p in work.iterdir():
                    (packages/p.name).write_bytes(p.read_bytes())
                if target=='windows-x64':
                    p=packages/proof['packages'][0]['name']
                    if scenario=='missing': p.unlink()
                    if scenario=='corrupt': p.write_bytes(b'altered bytes!!!!')
                    if scenario=='extra': (packages/'extra').write_bytes(b'extra')
                    if scenario=='wrong-sha': proof['source_sha']='b'*40
                    if scenario=='wrong-run': proof['run_id']='456'
                    if scenario=='duplicate': proof['packages'][1]=proof['packages'][0]
                    if scenario=='traversal': proof['packages'][0]['name']='../escape'
                path=proofs/target;path.mkdir()
                (path/'package-provenance.json').write_text(json.dumps(proof))
            execute(code,root,scenario=='valid','desktop '+scenario)


def android():
    code=source('android.yml','- name: Verify actual transferred APK bytes')
    for scenario in ('valid','missing','corrupt','extra','wrong-sha','wrong-run','missing-abi','wrong-digest'):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); (root/'apk').mkdir();(root/'proof').mkdir()
            p=root/'apk/app-debug.apk'
            with zipfile.ZipFile(p,'w') as z:
                for name in ('AndroidManifest.xml','classes.dex','lib/arm64-v8a/libfixture.so','lib/x86_64/libfixture.so'):
                    if scenario=='missing-abi' and 'x86_64' in name: continue
                    z.writestr(name,b'synthetic fixture')
            proof={'source_sha':SHA,'run_id':RUN,'packages':[{'name':p.name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}]}
            if scenario=='missing': p.unlink()
            if scenario=='corrupt':
                data=bytearray(p.read_bytes());data[0]^=1;p.write_bytes(data)
            if scenario=='extra': (p.parent/'extra').write_bytes(b'extra')
            if scenario=='wrong-sha': proof['source_sha']='b'*40
            if scenario=='wrong-run': proof['run_id']='456'
            if scenario=='wrong-digest': proof['packages'][0]['sha256']='0'*64
            (root/'proof/package-provenance.json').write_text(json.dumps(proof))
            execute(code,root,scenario=='valid','android '+scenario)


if __name__=='__main__':
    desktop()
    android()
    extension_self_test()
