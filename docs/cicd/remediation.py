"""Investigate advisory-provided compatible lock-only candidates in a temporary copy.
Never modify a tracked manifest, install, run, publish or adopt a candidate.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
import urllib.error
import urllib.request

from audit_candidates import scan

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path('native-access-extension/host/src-tauri/Cargo.toml')
LOCK = MANIFEST.with_name('Cargo.lock')
REGISTRY = 'registry+https://github.com/rust-lang/crates.io-index'


def version(text):
    if not re.fullmatch(r'\d+\.\d+\.\d+', text):
        return None
    return tuple(map(int, text.split('.')))


def compatible(old, new):
    a, b = version(old), version(new)
    if a is None or b is None or b <= a:
        return False
    if a[0]:
        return a[0] == b[0]
    return a[:2] == b[:2] and (a[1] != 0 or a == b)


def fixes(advisory, finding):
    if advisory.get('withdrawn'):
        return []
    if finding['advisory'] not in [advisory['id'], *advisory.get('aliases', [])]:
        raise ValueError('Advisory identity mismatch')
    result = set()
    for affected in advisory.get('affected', []):
        package = affected.get('package', {})
        if package.get('name') != finding['name'] or package.get('ecosystem') != 'crates.io':
            continue
        for interval in affected.get('ranges', []):
            if interval.get('type') != 'SEMVER':
                continue
            for event in interval.get('events', []):
                fixed = event.get('fixed')
                if fixed and compatible(finding['version'], fixed):
                    result.add(fixed)
    return sorted(result, key=version)


def advisory(identifier):
    if not re.fullmatch(r'[A-Za-z0-9-]+', identifier):
        raise ValueError('Invalid advisory ID')
    for attempt in range(3):
        try:
            with urllib.request.urlopen('https://api.osv.dev/v1/vulns/'+identifier, timeout=20) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code not in (408,429,500,502,503,504) or attempt==2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt==2:
                raise
        time.sleep(2**attempt)


def packages(data):
    result = set()
    for p in tomllib.loads(data.decode())['package']:
        if p.get('source') == REGISTRY:
            result.add((p['name'], p['version']))
        elif p.get('source'):
            raise ValueError('Unsupported dependency source')
    return result


def investigate(candidate, prior, out):
    audit = json.loads(prior.read_text())
    assert audit['complete'] and audit['identical_lockfiles']
    baseline = (candidate/LOCK).read_bytes()
    assert hashlib.sha256(baseline).hexdigest() == audit['second_lock_hashes'][str(LOCK)]
    before = packages(baseline)
    findings = audit['findings']
    assert findings and all((f['name'],f['version']) in before for f in findings)
    out.mkdir(parents=True, exist_ok=True)
    report = {'scope':'Isolated compatible lockfile-only experiments; no compilation, production adoption, or runtime compatibility claim',
              'baseline_sha256':hashlib.sha256(baseline).hexdigest(),'attempts':[],'complete':False}
    try:
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)/'src-tauri'
            shutil.copytree(ROOT/MANIFEST.parent,work)
            manifest = work/'Cargo.toml'
            original_manifest = manifest.read_bytes()
            lock = work/'Cargo.lock'
            for f in findings:
                details = advisory(f['advisory'])
                row = {**f,'summary':details.get('summary'),'withdrawn':details.get('withdrawn'),
                       'all_affected_ranges':[a.get('ranges',[]) for a in details.get('affected',[]) if a.get('package',{}).get('name')==f['name']],
                       'compatible_fixes':fixes(details,f),'trials':[]}
                report['attempts'].append(row)
                for fixed in row['compatible_fixes'][:3]:
                    lock.write_bytes(baseline)
                    command=['cargo','update','--manifest-path',str(manifest),'-p',f['name']+'@'+f['version'],'--precise',fixed]
                    env=dict(os.environ,CARGO_NET_RETRY='2',CARGO_HTTP_TIMEOUT='25')
                    p=subprocess.run(command,cwd=work,env=env,text=True,capture_output=True,timeout=90)
                    trial={'fixed':fixed,'resolver_exit':p.returncode,'resolver_output':(p.stdout+p.stderr)[-6000:]}
                    row['trials'].append(trial)
                    if p.returncode:
                        continue
                    assert manifest.read_bytes()==original_manifest
                    data=lock.read_bytes()
                    after=packages(data)
                    trial.update({'added_versions':sorted(after-before),'removed_versions':sorted(before-after),
                                  'sha256':hashlib.sha256(data).hexdigest()})
                    metadata=subprocess.run(['cargo','metadata','--manifest-path',str(manifest),'--locked','--no-deps','--format-version','1'],cwd=work,env=env,text=True,capture_output=True,timeout=30)
                    trial['metadata_exit']=metadata.returncode
                    trial['advisories']=scan(after)
                    (out/(f['name']+'-'+fixed+'.Cargo.lock')).write_bytes(data)
            report['complete']=True
    finally:
        (out/'remediation.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))
    print('Candidate investigation finished; production security gate remains unchanged.')


def self_test():
    assert compatible('1.2.3','1.3.0')
    assert compatible('0.5.5','0.5.6')
    assert not compatible('0.5.5','0.6.0')
    assert not compatible('1.2.3','2.0.0')
    assert not compatible('1.2.3','1.2.2')
    assert not compatible('0.0.1','0.0.2')
    f={'name':'fixture','version':'0.5.5','advisory':'TEST-1'}
    a={'id':'TEST-1','affected':[{'package':{'name':'fixture','ecosystem':'crates.io'},'ranges':[{'type':'SEMVER','events':[{'fixed':'0.5.6'},{'fixed':'0.6.0'},{'fixed':'0.5.4'}]}]}]}
    assert fixes(a,f)==['0.5.6']
    print('PASS candidate version and advisory filter fixtures')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--self-test',action='store_true')
    p.add_argument('candidate',nargs='?',type=Path)
    p.add_argument('audit',nargs='?',type=Path)
    p.add_argument('out',nargs='?',type=Path)
    a=p.parse_args()
    if a.self_test:
        self_test()
    elif a.candidate and a.audit and a.out:
        investigate(a.candidate,a.audit,a.out)
    else:
        p.error('provide candidate, audit and output or --self-test')
