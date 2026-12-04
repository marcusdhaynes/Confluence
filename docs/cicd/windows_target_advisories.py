"""Report target-specific Cargo resolution without building or changing tracked files."""
import hashlib
import json
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import tomllib

ROOT=Path(__file__).resolve().parents[2]
REL=Path('native-access-extension/host/src-tauri')
TARGET='x86_64-pc-windows-msvc'


def run_tree(command, path, env, timeout):
    result=subprocess.run(command,cwd=path,env=env,text=True,capture_output=True,timeout=timeout)
    if result.returncode:
        print(result.stderr,flush=True)
        result.check_returncode()
    return result


def main():
    audit=json.loads((ROOT/'prior-audit/rust-audit.json').read_text())
    assert audit['complete'] and audit['identical_lockfiles']
    lock=(ROOT/'candidate'/REL/'Cargo.lock').read_bytes()
    assert hashlib.sha256(lock).hexdigest()==audit['second_lock_hashes'][str(REL/'Cargo.lock')]
    report={'target':TARGET,'scope':'Cargo resolved normal/build dependency paths; feature/platform graph, not compiled machine code or exploitability','findings':[]}
    env=dict(os.environ,CARGO_NET_RETRY='2',CARGO_HTTP_TIMEOUT='25')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'src-tauri'
        shutil.copytree(ROOT/REL,path)
        (path/'Cargo.lock').write_bytes(lock)
        manifest=(path/'Cargo.toml').read_bytes()
        cmd=['cargo','tree','--locked','--target',TARGET,'--edges','normal,build']
        complete=run_tree(cmd+['--prefix','none','--format','{p}'],path,env,180)
        lines=complete.stdout.splitlines()
        assert any(line.startswith('confluence-host v') for line in lines), 'Missing root package'
        for finding in audit['findings']:
            spec=finding['name']+'@'+finding['version']
            label=finding['name']+' v'+finding['version']
            present=any(line==label or line.startswith(label+' ') for line in lines)
            row={**finding,'present_in_target_normal_build_graph':present}
            if present:
                inverse=run_tree(cmd+['--invert',spec,'--prefix','indent','--format','{p} {f}'],path,env,60)
                row['inverse_feature_tree']=inverse.stdout
            report['findings'].append(row)
        assert (path/'Cargo.lock').read_bytes()==lock and (path/'Cargo.toml').read_bytes()==manifest
    (ROOT/'windows-target-advisories.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__': main()
