"""Read-only dependency audit. No changes to application manifests or locks.
Extension mode is a mandatory exact-build publication gate. Ecosystem mode
covers resolved Linux Python/npm inputs and declared Android direct dependencies,
not a complete cross-platform SBOM.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tomllib
from audit_candidates import request_batch

def scan(packages,query=request_batch):
    findings=[]
    ordered=sorted(set(packages))
    if not ordered: raise ValueError('Empty dependency inventory')
    for offset in range(0,len(ordered),50):
        pending=[{'package':{'ecosystem':e,'name':n},'version':v} for e,n,v in ordered[offset:offset+50]]
        for _ in range(20):
            if not pending: break
            results=query(pending)
            if len(results)!=len(pending): raise ValueError('Incomplete advisory response')
            following=[]
            for q,r in zip(pending,results):
                if not isinstance(r,dict): raise ValueError('Invalid advisory response')
                for item in r.get('vulns',[]):
                    findings.append({**q,'advisory':item['id']})
                if r.get('next_page_token'): following.append({**q,'page_token':r['next_page_token']})
            pending=following
        if pending: raise ValueError('Advisory pagination limit exceeded')
    return findings

def extension_packages(data):
    entries=tomllib.loads(data.decode())['package']
    packages=set()
    for item in entries:
        source=item.get('source','')
        if source=='registry+https://github.com/rust-lang/crates.io-index':
            packages.add(('crates.io',item['name'],item['version']))
        elif source:
            raise ValueError('Unsupported dependency source: '+item['name'])
    if not packages: raise ValueError('Empty registry dependency inventory')
    return packages

def extension(root):
    raw=(root/'Cargo.lock').read_bytes()
    proof=json.loads((root/'proof.json').read_text(encoding='utf-8-sig'))
    for key,env in [('source_sha','GITHUB_SHA'),('run_id','GITHUB_RUN_ID'),('lock_sha','EXPECTED_LOCK'),('package_sha','EXPECTED_PACKAGE')]:
        expected=os.environ[env]
        if not expected or str(proof[key])!=expected: raise ValueError('Invalid build provenance: '+key)
    if not re.fullmatch('[a-f0-9]{64}',proof['package_sha']) or hashlib.sha256(raw).hexdigest()!=proof['lock_sha']:
        raise ValueError('Exact build lock digest mismatch')
    return extension_packages(raw),proof

def ecosystems(root):
    p=json.loads((root/'pip.json').read_text())
    n=json.loads((root/'package-lock.json').read_text())
    packages={('PyPI',x['metadata']['name'],x['metadata']['version']) for x in p['install']}
    for path,x in n['packages'].items():
        if not path: continue
        packages.add(('npm',x.get('name') or path.rsplit('node_modules/',1)[-1],x['version']))
    assert any(e=='npm' and n=='playwright' and v=='1.56.1' for e,n,v in packages)
    for name in ('pyinstaller','pygame','av'):
        assert any(e=='PyPI' and n.lower()==name for e,n,v in packages)
    project=Path(__file__).resolve().parents[2]
    gradle=(project/'android/build.gradle').read_text()
    app=(project/'android/app/build.gradle').read_text()
    version=re.search(r"id 'com.android.application' version '([^']+)'",gradle).group(1)
    packages.add(('Maven','com.android.tools.build:gradle',version))
    for name,version in re.findall(r"androidTestImplementation '([^']+):([^':]+)'",app):
        packages.add(('Maven',name,version))
    return packages,{'scope':'Linux resolved PyPI/npm and declared Android direct plugin/test dependencies; Android transitive and non-Linux Python resolution remain unqualified'}

def self_test():
    data=b'[[package]]\nname="x"\nversion="1.0.0"\nsource="registry+https://github.com/rust-lang/crates.io-index"\n'
    assert extension_packages(data)=={('crates.io','x','1.0.0')}
    for bad in [data.replace(b'registry+https://github.com/rust-lang/crates.io-index',b'git+https://example.invalid/x'),b'package=[]']:
        try: extension_packages(bad)
        except ValueError: pass
        else: raise AssertionError('Invalid inventory accepted')
    calls=[]
    def query(q):
        calls.append(q)
        if len(calls)==1: return [{'vulns':[{'id':'fixture-A'}],'next_page_token':'page2'}]
        assert q[0]['page_token']=='page2'
        return [{'vulns':[{'id':'fixture-B'}]}]
    assert [r['advisory'] for r in scan({('npm','x','1')},query)]==['fixture-A','fixture-B']
    try: scan({('PyPI','x','1')},lambda q: [])
    except ValueError: pass
    else: raise AssertionError('Incomplete advisory results accepted')
    print('PASS exact registry inventory, rejected unsupported/empty inventory, advisory pagination and incomplete response')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--self-test',action='store_true')
    p.add_argument('mode',nargs='?',choices=['extension','ecosystems'])
    p.add_argument('root',nargs='?',type=Path)
    p.add_argument('report',nargs='?',type=Path)
    args=p.parse_args()
    if args.self_test: self_test(); return
    if not all((args.mode,args.root,args.report)): p.error('mode, root and report required')
    result={'mode':args.mode,'complete':False}
    try:
        packages,proof=(extension(args.root) if args.mode=='extension' else ecosystems(args.root))
        result.update({'proof':proof,'packages':sorted(packages),'findings':scan(packages)})
        result['complete']=True
    finally:
        args.report.write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps(result,indent=2),flush=True)
    if result['findings']: raise SystemExit('Unresolved advisories: publication/qualification denied')

if __name__=='__main__': main()
